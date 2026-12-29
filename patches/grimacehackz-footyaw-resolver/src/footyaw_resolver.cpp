#include "footyaw_resolver.h"
#include <cmath>
namespace footyaw {
bool Store::ReadVarint(const std::uint8_t*& p,const std::uint8_t* end,std::uint64_t& v) {
 v=0; for(unsigned shift=0;shift<64 && p<end;shift+=7){const auto b=*p++;v|=std::uint64_t(b&127)<<shift;if(!(b&128))return true;} return false;
}
bool Store::SkipField(unsigned w,const std::uint8_t*& p,const std::uint8_t* e) {
 std::uint64_t n=0; switch(w){case 0:return ReadVarint(p,e,n);case 1:if(e-p<8)return false;p+=8;return true;case 2:if(!ReadVarint(p,e,n)||n>std::uint64_t(e-p))return false;p+=std::size_t(n);return true;case 5:if(e-p<4)return false;p+=4;return true;default:return false;}
}
bool Store::ParseEntity(const std::uint8_t* d,std::size_t n,int& idx,int& yaw,bool& has) {
 idx=-1;yaw=0;has=false;const auto* p=d;const auto* e=d+n;
 while(p<e){std::uint64_t k=0,v=0;if(!ReadVarint(p,e,k)||!k)return false;unsigned f=unsigned(k>>3),w=unsigned(k&7);
  if((f==1||f==6)&&w==0){if(!ReadVarint(p,e,v))return false;int x=static_cast<std::int32_t>(v);if(f==1)idx=x;else{yaw=x;has=true;}}
  else if(!SkipField(w,p,e))return false;
 } return true;
}
bool Store::ParseAndStore(const std::uint8_t* d,std::size_t n,float now) {
 if(!d||!n||!std::isfinite(now))return false;const auto* p=d;const auto* e=d+n;bool any=false;
 while(p<e){std::uint64_t k=0;if(!ReadVarint(p,e,k)||!k)return any;unsigned f=unsigned(k>>3),w=unsigned(k&7);
  if(f==2&&w==2){std::uint64_t len=0;if(!ReadVarint(p,e,len)||len>std::uint64_t(e-p))return any;int idx=-1,yaw=0;bool has=false;
   if(ParseEntity(p,std::size_t(len),idx,yaw,has)&&has&&idx>=1&&idx<=kMaxPlayers&&yaw>=-180&&yaw<=180){auto& s=m_samples[std::size_t(idx)];s.yaw=float(yaw);s.received_at=now;s.entity_index=idx;s.valid=true;any=true;}p+=std::size_t(len);
  }else if(!SkipField(w,p,e))return any;
 }return any;
}
bool Store::Get(int idx,float now,Sample& out,float age) const {
 if(idx<1||idx>kMaxPlayers||!std::isfinite(now)||!std::isfinite(age)||age<0)return false;const auto& s=m_samples[std::size_t(idx)];
 if(!s.valid||now<s.received_at||now-s.received_at>age)return false;out=s;return true;
}
void Store::Clear(){for(auto& s:m_samples)s=Sample{};}
}