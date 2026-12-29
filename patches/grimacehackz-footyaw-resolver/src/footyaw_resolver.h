#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
namespace footyaw {
struct Sample { float yaw=0.f; float received_at=-1.f; int entity_index=-1; bool valid=false; };
class Store {
public:
 static constexpr int kMaxPlayers=64;
 static constexpr float kMaxAge=1.5f;
 bool ParseAndStore(const std::uint8_t* data,std::size_t size,float now);
 bool Get(int entity_index,float now,Sample& out,float max_age=kMaxAge) const;
 void Clear();
private:
 std::array<Sample,kMaxPlayers+1> m_samples{};
 static bool ReadVarint(const std::uint8_t*& p,const std::uint8_t* end,std::uint64_t& value);
 static bool SkipField(unsigned wire,const std::uint8_t*& p,const std::uint8_t* end);
 static bool ParseEntity(const std::uint8_t* data,std::size_t size,int& index,int& yaw,bool& has_yaw);
};
}