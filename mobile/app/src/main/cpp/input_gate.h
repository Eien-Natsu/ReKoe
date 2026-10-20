#pragma once
#include <memory>
#include <vector>

namespace rekoe {
struct GateAudio {
  std::vector<float> audio, gain, scores;
};

// Fixed settings match the accepted Python replay, including its pending onset.
class SpeechGate {
 public:
  GateAudio Push(const float* audio, int count, float score);
  GateAudio Finish();
  void Reset();
 private:
  GateAudio Emit(int count);
  std::vector<float> audio_;
  std::vector<unsigned char> mask_;
  double gain_ = 0;
  int remaining_ = 0;
  bool active_ = false, finished_ = false;
};

class InputGate {
 public:
  explicit InputGate(const char* model);
  ~InputGate();
  GateAudio Process(const float* audio, int count);
  GateAudio Finish();
  void Reset();
 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};
}
