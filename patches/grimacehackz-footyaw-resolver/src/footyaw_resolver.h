#pragma once
#include <array>
#include <cstddef>
#include <cstdint>

namespace footyaw {
struct Sample {
 float yaw=0.f;
 float received_at=-1.f;
 int entity_index=-1;
 bool valid=false;
};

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

struct Candidate {
 float eye_yaw=0.f;
 // This is the foot yaw predicted by running the candidate eye yaw through
 // the local animation-state reconstruction, not the candidate eye yaw itself.
 float predicted_foot_yaw=0.f;
 float prior_weight=1.f;
 float weight=0.f;
 float foot_yaw_error=0.f;
};

// Ranks resolver candidates using the server-networked foot yaw as evidence.
// Candidates must carry their predicted foot yaw from the animation-state pass.
// Misses advance through the ranked list, so this remains brute-force resolution.
class BruteForce {
public:
 static constexpr std::size_t kMaxCandidates=32;
 static float FootYawWeight(const Sample& sample,float predicted_foot_yaw,float now,
                            float sigma_degrees=15.f,float max_age=Store::kMaxAge);
 static bool OrderByFootYaw(const Store& store,int entity_index,float now,
                            Candidate* candidates,std::size_t count,
                            float sigma_degrees=15.f,float max_age=Store::kMaxAge);
 static bool GetCandidateByMiss(const Store& store,int entity_index,float now,
                                Candidate* candidates,std::size_t count,int missed_shots,
                                float& out_eye_yaw,float sigma_degrees=15.f,
                                float max_age=Store::kMaxAge);
private:
 static float NormalizeYaw(float yaw);
 static float AngleDifference(float a,float b);
};
}