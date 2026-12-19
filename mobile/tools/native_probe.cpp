#include "engine.h"
#include <chrono>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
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
    if (argc < 5) throw std::runtime_error("native_probe voice_directory input noise_file_or_- output_f32 [shared_directory] [--block N] [--input-model FILE] [--float]");
    std::string shared = argv[1], model;
    int block = 2560; bool floats = false;
    for (int i = 5; i < argc; ++i) {
      std::string option = argv[i];
      if (option == "--float") floats = true;
      else if (option == "--block" && i + 1 < argc) block = std::stoi(argv[++i]);
      else if (option == "--input-model" && i + 1 < argc) model = argv[++i];
      else if (option.rfind("--", 0) == 0) throw std::invalid_argument("Unknown option");
      else shared = option;
    }
    if (block < 1 || block > 2560) throw std::invalid_argument("Invalid block size");
    rekoe::Engine engine(shared, argv[1]);
    engine.SetInputGate(model);
    std::vector<float> pcm;
    if (floats) pcm = Read<float>(argv[2]);
    else for (int16_t sample : Read<int16_t>(argv[2])) pcm.push_back(sample / 32768.f);
    if (std::string(argv[3]) != "-") engine.SetTestNoise(Read<float>(argv[3]));
    std::vector<float> converted;
    auto begin = std::chrono::steady_clock::now();
    for (size_t pos = 0; pos < pcm.size(); pos += block) {
      int count = std::min<size_t>(block, pcm.size() - pos);
      auto wave = engine.Process(pcm.data() + pos, count); converted.insert(converted.end(), wave.begin(), wave.end());
    }
    auto wave = engine.Flush(); converted.insert(converted.end(), wave.begin(), wave.end());
    double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
    std::ofstream out(argv[4], std::ios::binary); out.write(reinterpret_cast<char*>(converted.data()), converted.size() * sizeof(float));
    std::cout << "{\"samples\":" << converted.size() << ",\"rtf\":" << seconds / (pcm.size() / 16000.) << "}\n";
    return 0;
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
