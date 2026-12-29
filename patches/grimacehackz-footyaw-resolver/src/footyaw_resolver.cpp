#include "footyaw_resolver.h"
#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdio>

namespace footyaw {
namespace {
DebugCallback g_debug_callback=nullptr;
}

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

bool Store::ReadVarint(const std::uint8_t*& p,const std::uint8_t* end,std::uint64_t& v) {
 v=0;
 for(unsigned shift=0;shift<64 && p<end;shift+=7) {
  const auto b=*p++;
  v|=std::uint64_t(b&127)<<shift;
  if(!(b&128)) return true;
 }
 return false;
}

bool Store::SkipField(unsigned w,const std::uint8_t*& p,const std::uint8_t* e) {
 std::uint64_t n=0;
 switch(w) {
 case 0: return ReadVarint(p,e,n);
 case 1: if(e-p<8) return false; p+=8; return true;
 case 2: if(!ReadVarint(p,e,n)||n>std::uint64_t(e-p)) return false; p+=std::size_t(n); return true;
 case 5: if(e-p<4) return false; p+=4; return true;
 default: return false;
 }
}

bool Store::ParseEntity(const std::uint8_t* d,std::size_t n,int& idx,int& yaw,bool& has) {
 idx=-1; yaw=0; has=false;
 const auto* p=d; const auto* e=d+n;
 while(p<e) {
  std::uint64_t k=0,v=0;
  if(!ReadVarint(p,e,k)||!k) return false;
  unsigned f=unsigned(k>>3),w=unsigned(k&7);
  if((f==1||f==6)&&w==0) {
   if(!ReadVarint(p,e,v)) return false;
   int x=static_cast<std::int32_t>(v);
   if(f==1) idx=x; else { yaw=x; has=true; }
  } else if(!SkipField(w,p,e)) return false;
 }
 return true;
}

bool Store::ParseAndStore(const std::uint8_t* d,std::size_t n,float now) {
 if(!d||!n||!std::isfinite(now)) {
  DebugLog("packet rejected: data=%p size=%zu curtime=%.3f",static_cast<const void*>(d),n,now);
  return false;
 }
 const auto* p=d; const auto* e=d+n; bool any=false;
 while(p<e) {
  std::uint64_t k=0;
  if(!ReadVarint(p,e,k)||!k) {
   DebugLog("malformed spotted-entity protobuf while reading outer key");
   return any;
  }
  unsigned f=unsigned(k>>3),w=unsigned(k&7);
  if(f==2&&w==2) {
   std::uint64_t len=0;
   if(!ReadVarint(p,e,len)||len>std::uint64_t(e-p)) {
    DebugLog("malformed spotted-entity update: invalid nested length");
    return any;
   }
   int idx=-1,yaw=0; bool has=false;
   const bool parsed=ParseEntity(p,std::size_t(len),idx,yaw,has);
   if(parsed&&has&&idx>=1&&idx<=kMaxPlayers&&yaw>=-180&&yaw<=180) {
    auto& s=m_samples[std::size_t(idx)];
    const float previous=s.yaw;
    const bool had_previous=s.valid;
    s.yaw=float(yaw); s.received_at=now; s.entity_index=idx; s.valid=true; any=true;
    if(had_previous)
     DebugLog("sample update: entity=%d foot_yaw=%.1f time=%.3f previous=%.1f",
              idx,s.yaw,now,previous);
    else
     DebugLog("sample update: entity=%d foot_yaw=%.1f time=%.3f previous=none",
              idx,s.yaw,now);
   } else {
    DebugLog("entity update ignored: parsed=%d entity=%d has_yaw=%d yaw=%d",
             parsed?1:0,idx,has?1:0,yaw);
   }
   p+=std::size_t(len);
  } else if(!SkipField(w,p,e)) {
   DebugLog("malformed spotted-entity protobuf: unsupported or truncated field %u wire=%u",f,w);
   return any;
  }
 }
 if(!any) DebugLog("spotted-entity packet parsed; no usable foot-yaw samples");
 return any;
}

bool Store::Get(int idx,float now,Sample& out,float age) const {
 if(idx<1||idx>kMaxPlayers||!std::isfinite(now)||!std::isfinite(age)||age<0.f) {
  DebugLog("sample lookup rejected: entity=%d curtime=%.3f max_age=%.3f",idx,now,age);
  return false;
 }
 const auto& s=m_samples[std::size_t(idx)];
 if(!s.valid) {
  DebugLog("sample missing: entity=%d",idx);
  return false;
 }
 const float elapsed=now-s.received_at;
 if(elapsed<0.f||elapsed>age) {
  DebugLog("sample expired: entity=%d foot_yaw=%.1f age=%.3f limit=%.3f",
           idx,s.yaw,elapsed,age);
  return false;
 }
 out=s;
 return true;
}

void Store::Clear() {
 for(auto& s:m_samples) s=Sample{};
 DebugLog("all stored foot-yaw samples cleared");
}

float BruteForce::NormalizeYaw(float yaw) {
 while(yaw>180.f) yaw-=360.f;
 while(yaw< -180.f) yaw+=360.f;
 return yaw;
}

float BruteForce::AngleDifference(float a,float b) {
 return NormalizeYaw(a-b);
}

float BruteForce::FootYawWeight(const Sample& sample,float predicted,float now,
                                float sigma,float max_age) {
 if(!sample.valid||!std::isfinite(sample.yaw)||!std::isfinite(predicted)||
    !std::isfinite(now)||!std::isfinite(sigma)||!std::isfinite(max_age)||
    sigma<=0.f||max_age<=0.f||now<sample.received_at)
  return 0.f;
 const float age=now-sample.received_at;
 if(age>max_age) return 0.f;
 const float error=std::fabs(AngleDifference(predicted,sample.yaw));
 const float normalized=error/sigma;
 const float angular=std::exp(-0.5f*normalized*normalized);
 const float freshness=std::max(0.f,1.f-age/max_age);
 return angular*freshness;
}

bool BruteForce::OrderByFootYaw(const Store& store,int index,float now,
                                Candidate* candidates,std::size_t count,
                                float sigma,float max_age) {
 if(!candidates||count==0||count>kMaxCandidates) {
  DebugLog("candidate ordering rejected: ptr=%p count=%zu max=%zu",
           static_cast<void*>(candidates),count,kMaxCandidates);
  return false;
 }
 Sample sample;
 if(!store.Get(index,now,sample,max_age)) {
  DebugLog("candidate ordering skipped: no fresh network foot-yaw for entity=%d",index);
  return false;
 }
 const float sample_age=now-sample.received_at;
 DebugLog("weighting %zu candidates: entity=%d network_foot_yaw=%.1f sample_age=%.3f sigma=%.1f",
          count,index,sample.yaw,sample_age,sigma);
 for(std::size_t i=0;i<count;++i) {
  Candidate& c=candidates[i];
  const float prior=std::isfinite(c.prior_weight)?std::max(0.f,c.prior_weight):0.f;
  c.foot_yaw_error=std::fabs(AngleDifference(c.predicted_foot_yaw,sample.yaw));
  const float evidence=FootYawWeight(sample,c.predicted_foot_yaw,now,sigma,max_age);
  c.weight=prior*(1.f+3.f*evidence);
  DebugLog("candidate input[%zu]: eye_yaw=%.1f predicted_foot_yaw=%.1f error=%.1f prior=%.3f evidence=%.3f weight=%.3f",
           i,c.eye_yaw,c.predicted_foot_yaw,c.foot_yaw_error,prior,evidence,c.weight);
 }
 for(std::size_t i=1;i<count;++i) {
  Candidate current=candidates[i];
  std::size_t j=i;
  while(j>0&&candidates[j-1].weight<current.weight) {
   candidates[j]=candidates[j-1];
   --j;
  }
  candidates[j]=current;
 }
 for(std::size_t i=0;i<count;++i) {
  DebugLog("candidate rank[%zu]: eye_yaw=%.1f predicted_foot_yaw=%.1f error=%.1f weight=%.3f",
           i,candidates[i].eye_yaw,candidates[i].predicted_foot_yaw,
           candidates[i].foot_yaw_error,candidates[i].weight);
 }
 return true;
}

bool BruteForce::GetCandidateByMiss(const Store& store,int index,float now,
                                    Candidate* candidates,std::size_t count,int misses,
                                    float& out,float sigma,float max_age) {
 if(!OrderByFootYaw(store,index,now,candidates,count,sigma,max_age)) {
  DebugLog("no weighted candidate returned: entity=%d misses=%d",index,misses);
  return false;
 }
 const std::size_t step=misses<0?0:std::size_t(misses)%count;
 out=candidates[step].eye_yaw;
 DebugLog("selected by miss count: entity=%d misses=%d rank=%zu eye_yaw=%.1f foot_yaw=%.1f error=%.1f weight=%.3f",
          index,misses,step,out,candidates[step].predicted_foot_yaw,
          candidates[step].foot_yaw_error,candidates[step].weight);
 return true;
}
}