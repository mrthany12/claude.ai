#include "footyaw_resolver.h"
#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdio>

namespace footyaw {
namespace {
DebugCallback g_debug_callback=nullptr;
float NormalizeYaw(float yaw) {
 while(yaw>180.f) yaw-=360.f;
 while(yaw< -180.f) yaw+=360.f;
 return yaw;
}
std::uint32_t CrcUpdate(std::uint32_t crc,std::uint8_t value) {
 for(int i=0;i<8;i++) {
  const std::uint32_t mix=(crc^value)&1u;
  crc>>=1;
  if(mix) crc^=0xedb88320u;
  value>>=1;
 }
 return crc;
}
}

Store g_footyaw_store{};

void SetDebugCallback(DebugCallback callback) {
 g_debug_callback=callback;
 DebugLog("debug callback %s",callback?"installed":"disabled");
}

void DebugLog(const char* format,...) {
 if(!g_debug_callback||!format) return;
 char message[512]{};
 va_list args;
 va_start(args,format);
 std::vsnprintf(message,sizeof(message),format,args);
 va_end(args);
 message[sizeof(message)-1]='\\0';
 g_debug_callback(message);
}

bool Store::ReadVarint(const std::uint8_t*& p,const std::uint8_t* end,std::uint64_t& value) {
 value=0;
 for(unsigned shift=0;shift<64 && p<end;shift+=7) {
  const std::uint8_t byte=*p++;
  value|=static_cast<std::uint64_t>(byte&0x7f)<<shift;
  if((byte&0x80)==0) return true;
 }
 return false;
}

bool Store::SkipField(unsigned wire,const std::uint8_t*& p,const std::uint8_t* end) {
 std::uint64_t length=0;
 switch(wire) {
 case 0: return ReadVarint(p,end,length);
 case 1: if(end-p<8) return false; p+=8; return true;
 case 2:
  if(!ReadVarint(p,end,length)||length>static_cast<std::uint64_t>(end-p)) return false;
  p+=static_cast<std::size_t>(length); return true;
 case 5: if(end-p<4) return false; p+=4; return true;
 default: return false;
 }
}

bool Store::ParseEntity(const std::uint8_t* data,std::size_t size,int& index,int& yaw,bool& has_yaw) {
 index=-1; yaw=0; has_yaw=false;
 const std::uint8_t* p=data;
 const std::uint8_t* end=data+size;
 while(p<end) {
  std::uint64_t key=0,value=0;
  if(!ReadVarint(p,end,key)||key==0) return false;
  const unsigned field=static_cast<unsigned>(key>>3);
  const unsigned wire=static_cast<unsigned>(key&7);
  if((field==1||field==6)&&wire==0) {
   if(!ReadVarint(p,end,value)) return false;
   const int decoded=static_cast<std::int32_t>(value);
   if(field==1) index=decoded;
   else { yaw=decoded; has_yaw=true; }
  } else if(!SkipField(wire,p,end)) return false;
 }
 return true;
}

bool Store::ParseAndStore(const std::uint8_t* data,std::size_t size,float now) {
 if(!data||size==0||size>65536||!std::isfinite(now)) {
  DebugLog("packet rejected: data=%p bytes=%zu curtime=%.3f",
           static_cast<const void*>(data),size,now);
  return false;
 }
 const std::uint8_t* p=data;
 const std::uint8_t* end=data+size;
 bool stored=false;
 while(p<end) {
  std::uint64_t key=0;
  if(!ReadVarint(p,end,key)||key==0) {
   DebugLog("malformed spotted-entity protobuf: invalid outer field key");
   return stored;
  }
  const unsigned field=static_cast<unsigned>(key>>3);
  const unsigned wire=static_cast<unsigned>(key&7);
  if(field==2&&wire==2) {
   std::uint64_t length=0;
   if(!ReadVarint(p,end,length)||length>static_cast<std::uint64_t>(end-p)) {
    DebugLog("malformed spotted-entity protobuf: invalid entity length");
    return stored;
   }
   int index=-1,yaw=0;
   bool has_yaw=false;
   const bool parsed=ParseEntity(p,static_cast<std::size_t>(length),index,yaw,has_yaw);
   if(parsed&&has_yaw&&index>=1&&index<=kMaxPlayers&&yaw>=-180&&yaw<=180) {
    Sample& sample=m_samples[static_cast<std::size_t>(index)];
    const float previous=sample.yaw;
    const bool had_previous=sample.valid;
    sample.yaw=static_cast<float>(yaw);
    sample.received_at=now;
    sample.entity_index=index;
    sample.valid=true;
    stored=true;
    DebugLog("network sample: entity=%d foot_yaw=%.1f time=%.3f prev=%s%.1f",
             index,sample.yaw,now,had_previous?"":"n/a ",had_previous?previous:0.f);
   } else {
    DebugLog("entity update ignored: parsed=%d idx=%d has_yaw=%d yaw=%d",
             parsed?1:0,index,has_yaw?1:0,yaw);
   }
   p+=static_cast<std::size_t>(length);
  } else if(!SkipField(wire,p,end)) {
   DebugLog("malformed spotted-entity protobuf: unsupported/truncated field=%u wire=%u",field,wire);
   return stored;
  }
 }
 if(!stored) DebugLog("type-25 message parsed but contained no valid foot-yaw sample");
 return stored;
}

bool Store::Get(int index,float now,Sample& out,float max_age) const {
 if(index<1||index>kMaxPlayers||!std::isfinite(now)||!std::isfinite(max_age)||max_age<=0.f)
  return false;
 const Sample& sample=m_samples[static_cast<std::size_t>(index)];
 if(!sample.valid||now<sample.received_at||now-sample.received_at>max_age)
  return false;
 out=sample;
 return true;
}

void Store::Clear() {
 for(Sample& sample:m_samples) sample=Sample{};
 DebugLog("cleared all network foot-yaw samples");
}

float EyeYawWeight(const Sample& sample,float candidate_eye_yaw,float body_yaw,
                   float min_eye_offset,float max_eye_offset,float now,
                   float sigma,float max_age) {
 if(!sample.valid||!std::isfinite(sample.yaw)||!std::isfinite(candidate_eye_yaw)||
    !std::isfinite(body_yaw)||!std::isfinite(now)||!std::isfinite(sigma)||
    !std::isfinite(max_age)||sigma<=0.f||max_age<=0.f||now<sample.received_at)
  return 0.f;
 const float age=now-sample.received_at;
 if(age>max_age) return 0.f;

 const float side=NormalizeYaw(sample.yaw-body_yaw);
 const float preferred_offset=side>0.f?max_eye_offset:min_eye_offset;
 const float candidate_offset=NormalizeYaw(candidate_eye_yaw-sample.yaw);
 const float error=std::fabs(NormalizeYaw(candidate_offset-preferred_offset));
 const float normalized=error/sigma;
 const float angular=std::exp(-0.5f*normalized*normalized);
 const float freshness=std::max(0.f,1.f-age/max_age);
 return angular*freshness;
}
}
