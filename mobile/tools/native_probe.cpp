#include "engine.h"
#include <chrono>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

template<typename T> std::vector<T> Read(const char* path) {
  std::ifstream file(path, std::ios::binary | std::ios::ate);
  if (!file) throw std::runtime_error(path);
  auto bytes = file.tellg(); file.seekg(0);
  std::vector<T> values(static_cast<size_t>(bytes) / sizeof(T));
  file.read(reinterpret_cast<char*>(values.data()), bytes); return values;
}
int main(int argc, char** argv) {
  try {
    if (argc != 5 && argc != 6) throw std::runtime_error("native_probe voice_directory pcm_file noise_file output_f32 [shared_directory]");
    rekoe::Engine engine(argc == 6 ? argv[5] : argv[1], argv[1]);
    auto pcm = Read<int16_t>(argv[2]); engine.SetTestNoise(Read<float>(argv[3]));
    std::vector<float> converted;
    auto begin = std::chrono::steady_clock::now();
    for (size_t pos = 0; pos < pcm.size(); pos += 2560) {
      int count = std::min<size_t>(2560, pcm.size() - pos);
      std::vector<float> chunk(count);
      for (int i = 0; i < count; ++i) chunk[i] = pcm[pos + i] / 32768.f;
      auto wave = engine.Process(chunk.data(), count); converted.insert(converted.end(), wave.begin(), wave.end());
    }
    auto wave = engine.Flush(); converted.insert(converted.end(), wave.begin(), wave.end());
    double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
    std::ofstream out(argv[4], std::ios::binary); out.write(reinterpret_cast<char*>(converted.data()), converted.size() * sizeof(float));
    std::cout << "{\"samples\":" << converted.size() << ",\"rtf\":" << seconds / (pcm.size() / 16000.) << "}\n";
    return 0;
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
