#include "input_gate.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

std::vector<float> Read(const char* path) {
  std::ifstream f(path, std::ios::binary | std::ios::ate);
  if (!f || f.tellg() % 4 != 0) throw std::runtime_error("Invalid float input");
  std::vector<float> data(static_cast<size_t>(f.tellg()) / 4);
  f.seekg(0); f.read(reinterpret_cast<char*>(data.data()), data.size() * 4);
  return data;
}
void Save(const std::string& path, const std::vector<float>& values) {
  std::ofstream out(path, std::ios::binary);
  out.write(reinterpret_cast<const char*>(values.data()), values.size() * 4);
  if (!out) throw std::runtime_error("Output write failed");
}
void Append(rekoe::GateAudio& out, rekoe::GateAudio next) {
  out.audio.insert(out.audio.end(), next.audio.begin(), next.audio.end());
  out.gain.insert(out.gain.end(), next.gain.begin(), next.gain.end());
  out.scores.insert(out.scores.end(), next.scores.begin(), next.scores.end());
}
int main(int argc, char** argv) {
  try {
    if (argc != 5 && argc != 6) throw std::runtime_error("input_gate_probe model input.f32 output_prefix block_samples [scores.f32]");
    auto input = Read(argv[2]);
    const int block = std::stoi(argv[4]);
    if (block < 1 || block > 2560) throw std::invalid_argument("Invalid block size");
    rekoe::GateAudio out;
    auto begin = std::chrono::steady_clock::now();
    if (argc == 6) {
      rekoe::SpeechGate gate;
      auto scores = Read(argv[5]);
      if (scores.size() != (input.size() + 511) / 512) throw std::runtime_error("Invalid score count");
      for (size_t pos = 0; pos < input.size(); pos += 512)
        Append(out, gate.Push(input.data() + pos, std::min<size_t>(512, input.size() - pos), scores[pos / 512]));
      Append(out, gate.Finish());
      bool rejected = false;
      try { gate.Finish(); } catch (const std::logic_error&) { rejected = true; }
      if (!rejected) throw std::runtime_error("Repeated finish accepted");
    } else {
      rekoe::InputGate gate(argv[1]);
      for (int pass = 0; pass < 2; ++pass) {
        rekoe::GateAudio current;
        for (size_t pos = 0; pos < input.size(); pos += block)
          Append(current, gate.Process(input.data() + pos, std::min<size_t>(block, input.size() - pos)));
        Append(current, gate.Finish());
        bool rejected = false;
        try { gate.Finish(); } catch (const std::logic_error&) { rejected = true; }
        if (!rejected) throw std::runtime_error("Repeated finish accepted");
        if (pass == 0) out = current;
        else if (out.audio != current.audio || out.gain != current.gain || out.scores != current.scores)
          throw std::runtime_error("Reset changed output");
        gate.Reset();
      }
    }
    if (out.audio.size() != input.size() || out.gain.size() != input.size()) throw std::runtime_error("Duration changed");
    Save(std::string(argv[3]) + ".audio", out.audio);
    Save(std::string(argv[3]) + ".gain", out.gain);
    Save(std::string(argv[3]) + ".scores", out.scores);
    double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
    std::cout << "{\"samples\":" << out.audio.size() << ",\"wall_seconds_including_load_and_reset_replay\":" << seconds << "}\n";
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
