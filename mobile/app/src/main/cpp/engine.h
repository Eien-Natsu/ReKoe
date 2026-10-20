#pragma once
#include <memory>
#include <string>
#include <vector>

namespace rekoe {
class Engine {
 public:
  explicit Engine(const std::string& directory, int threads = 4);
  Engine(const std::string& shared_directory, const std::string& voice_directory, int threads = 4);
  ~Engine();
  void Reset();
  std::vector<float> Process(const float* samples, int count);
  std::vector<float> Flush();
  void SetTestNoise(std::vector<float> noise);
  void SetInputGate(const std::string& model);
 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};
}
