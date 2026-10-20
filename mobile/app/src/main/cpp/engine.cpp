// MeanVC2 runtime port, modified by eien-natsu for Android.
// Upstream attribution and licenses: THIRD_PARTY_NOTICES.md.
#include "engine.h"
#include "input_gate.h"
#include "fbank_impl.h"
#include <onnxruntime_cxx_api.h>
#include <array>
#include <fstream>
#include <random>
#include <stdexcept>
#include <unordered_map>

namespace rekoe {
namespace {
constexpr int kChunk = 12, kFuture = 4, kBnDim = 256, kMelDim = 80;
std::vector<float> Read(const std::string& path, size_t count) {
  std::ifstream file(path, std::ios::binary);
  std::vector<float> value(count);
  if (!file.read(reinterpret_cast<char*>(value.data()), count * sizeof(float)))
    throw std::runtime_error("Cannot read " + path);
  return value;
}
struct Tensor {
  std::vector<int64_t> dims;
  std::vector<float> values;
};
Tensor Copy(Ort::Value& value) {
  auto info = value.GetTensorTypeAndShapeInfo();
  const float* p = value.GetTensorData<float>();
  return {info.GetShape(), std::vector<float>(p, p + info.GetElementCount())};
}
struct Feed {
  std::unordered_map<std::string, Tensor> floats;
  std::unordered_map<std::string, std::vector<int64_t>> ints;
  std::vector<Ort::Value> Bind(const std::vector<std::string>& names) {
    const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    std::vector<Ort::Value> result;
    for (const auto& name : names) {
      if (ints.count(name)) {
        auto& v = ints.at(name);
        result.push_back(Ort::Value::CreateTensor<int64_t>(memory, v.data(), v.size(), nullptr, 0));
      } else {
        auto& tensor = floats.at(name);
        // Empty first-call KV caches still need a non-null buffer in ORT.
        if (tensor.values.empty()) tensor.values.reserve(1);
        result.push_back(Ort::Value::CreateTensor<float>(memory, tensor.values.data(), tensor.values.size(),
                                                        tensor.dims.data(), tensor.dims.size()));
      }
    }
    return result;
  }
};
struct Session {
  Ort::Session session;
  std::vector<std::string> inputs, outputs;
  Session(Ort::Env& env, const std::string& path, int threads) : session([&]() {
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(threads);
    options.SetInterOpNumThreads(1);
    options.AddConfigEntry("session.intra_op.allow_spinning", "0");
    options.SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_ENABLE_ALL);
    return Ort::Session(env, path.c_str(), options);
  }()) {
    Ort::AllocatorWithDefaultOptions alloc;
    for (size_t i = 0; i < session.GetInputCount(); ++i)
      inputs.emplace_back(session.GetInputNameAllocated(i, alloc).get());
    for (size_t i = 0; i < session.GetOutputCount(); ++i)
      outputs.emplace_back(session.GetOutputNameAllocated(i, alloc).get());
  }
  std::vector<Ort::Value> Run(Feed& feed) {
    auto tensors = feed.Bind(inputs);
    std::vector<const char*> in, out;
    for (auto& s : inputs) in.push_back(s.c_str());
    for (auto& s : outputs) out.push_back(s.c_str());
    return session.Run(Ort::RunOptions{nullptr}, in.data(), tensors.data(), in.size(), out.data(), out.size());
  }
};
void Append(std::vector<float>& dst, const std::vector<float>& src) { dst.insert(dst.end(), src.begin(), src.end()); }
}

struct Engine::Impl {
  std::unique_ptr<InputGate> input_gate;
  vc::Fbank fbank;
  Ort::Env env{ORT_LOGGING_LEVEL_ERROR, "rekoe"};
  Session asr, dit, vocos;
  Tensor spks, gtm_k, gtm_v, att, cnn;
  std::array<Tensor, 8> kv;
  std::vector<float> samples, frames, encoder_tail, bn, noise_tail, mel_tail, wav_tail;
  std::vector<float> test_noise;
  size_t noise_pos = 0;
  int64_t asr_offset = 8, vc_offset = 0;
  std::mt19937 random{42};
  std::normal_distribution<float> normal{0, 1};

  Impl(const std::string& shared, const std::string& voice, int threads)
      : fbank(Read(shared + "/mel_matrix.f32", 80 * 257)), asr(env, shared + "/asr.onnx", threads),
        dit(env, voice + "/dit.onnx", threads), vocos(env, shared + "/vocos.onnx", threads),
        spks{{1, 256}, Read(voice + "/spks.f32", 256)},
        gtm_k{{1, 32, 256}, Read(voice + "/gtm_k.f32", 32 * 256)},
        gtm_v{{1, 32, 256}, Read(voice + "/gtm_v.f32", 32 * 256)} { Reset(); }

  void Reset() {
    if (input_gate) input_gate->Reset();
    samples.clear(); frames.clear(); encoder_tail.clear(); bn.clear(); noise_tail.clear();
    mel_tail.clear(); wav_tail.clear(); asr_offset = 8; vc_offset = 0; noise_pos = 0;
    att = {{6, 4, 8, 128}, std::vector<float>(6 * 4 * 8 * 128)};
    cnn = {{6, 1, 256, 8}, std::vector<float>(6 * 256 * 8)};
    for (auto& t : kv) t = {{1, 2, 0, 64}, {}};
    random.seed(42); normal.reset();
  }

  std::vector<float> Encode(const float* input, int count) {
    samples.insert(samples.end(), input, input + count);
    if (samples.size() < 400) return {};
    std::vector<float> scaled(samples.size()), fresh;
    for (size_t i = 0; i < samples.size(); ++i) scaled[i] = samples[i] * 32768.f;
    int emitted = fbank.Compute(scaled.data(), scaled.size(), fresh);
    samples.erase(samples.begin(), samples.begin() + emitted * 160);
    Append(frames, fresh);
    if (asr_offset >= 4000) asr_offset = std::max(att.dims[2], asr_offset - 4000);
    std::vector<float> content;
    int consumed = 0, available = frames.size() / 80;
    while (consumed + 19 <= available) {
      Feed feed;
      feed.floats["fb"] = {{1, 19, 80}, std::vector<float>(frames.begin() + consumed * 80, frames.begin() + (consumed + 19) * 80)};
      feed.floats["att_cache"] = att; feed.floats["cnn_cache"] = cnn;
      feed.ints["offset"] = {asr_offset}; feed.ints["required"] = {8};
      auto outputs = asr.Run(feed);
      Append(content, Copy(outputs[0]).values);
      att = Copy(outputs[1]); cnn = Copy(outputs[2]);
      consumed += 16; asr_offset += 4;
    }
    frames.erase(frames.begin(), frames.begin() + consumed * 80);
    if (content.empty()) return {};
    std::vector<float> merged(encoder_tail); Append(merged, content);
    encoder_tail.assign(merged.end() - 256, merged.end());
    int input_frames = merged.size() / 256;
    if (input_frames < 2) return {};
    std::vector<float> up(16 * 256);
    for (int j = 1; j <= 16; ++j) {
      float pos = static_cast<float>(j * (input_frames - 1)) / 16.f;
      int low = static_cast<int>(pos), high = std::min(low + 1, input_frames - 1);
      float weight = pos - low;
      for (int c = 0; c < 256; ++c) up[(j - 1) * 256 + c] =
          merged[low * 256 + c] * (1.f - weight) + merged[high * 256 + c] * weight;
    }
    return up;
  }

  std::vector<float> Generate(const std::vector<float>& cond) {
    int length = cond.size() / 256;
    std::vector<float> x(length * 80);
    if (!test_noise.empty()) {
      if (noise_pos + x.size() > test_noise.size()) throw std::runtime_error("Test noise exhausted");
      std::copy_n(test_noise.begin() + noise_pos, x.size(), x.begin()); noise_pos += x.size();
    } else {
      for (auto& value : x) value = normal(random);
    }
    if (!noise_tail.empty()) std::copy(noise_tail.begin(), noise_tail.end(), x.begin());
    noise_tail.assign(x.end() - 4 * 80, x.end());
    if (vc_offset >= 4000) { vc_offset = 0; for (auto& t : kv) t = {{1, 2, 0, 64}, {}}; }
    const auto prior = kv;
    for (int step = 0; step < 2; ++step) {
      Feed feed;
      feed.floats["x"] = {{1, length, 80}, x};
      feed.floats["t"] = {{1}, {1.f - step * .5f}};
      feed.floats["r"] = {{1}, {.5f - step * .5f}};
      feed.floats["cond"] = {{1, length, 256}, cond};
      feed.floats["spks"] = spks; feed.floats["gtm_k"] = gtm_k; feed.floats["gtm_v"] = gtm_v;
      feed.ints["offset"] = {vc_offset};
      for (int j = 0; j < 8; ++j) feed.floats["kv_in_" + std::to_string(j)] = prior[j];
      auto outputs = dit.Run(feed);
      const float* u = outputs[0].GetTensorData<float>();
      for (size_t i = 0; i < x.size(); ++i) x[i] -= .5f * u[i];
      if (step == 1) for (int j = 0; j < 8; ++j) {
        kv[j] = Copy(outputs[j + 1]);
        // Python's shape-dependent branch is constant-folded during export.
        // Enforce upstream's per-layer sliding window at the native boundary.
        const int limit = j < 4 ? 36 : 24;
        const int length = kv[j].dims[2];
        if (length > limit) {
          std::vector<float> bounded(2 * limit * 64);
          for (int head = 0; head < 2; ++head)
            std::copy_n(kv[j].values.begin() + (head * length + length - limit) * 64,
                        limit * 64, bounded.begin() + head * limit * 64);
          kv[j] = {{1, 2, limit, 64}, std::move(bounded)};
        }
      }
    }
    vc_offset += 12;
    std::vector<float> mel(80 * 12);
    for (int t = 0; t < 12; ++t) for (int c = 0; c < 80; ++c) mel[c * 12 + t] = x[t * 80 + c];
    return Decode(mel);
  }

  std::vector<float> Decode(const std::vector<float>& mel) {
    int previous = mel_tail.empty() ? 0 : 2, length = previous + 12;
    std::vector<float> joined(80 * length);
    for (int c = 0; c < 80; ++c) {
      if (previous) std::copy_n(mel_tail.begin() + c * 2, 2, joined.begin() + c * length);
      std::copy_n(mel.begin() + c * 12, 12, joined.begin() + c * length + previous);
    }
    mel_tail.resize(80 * 2);
    for (int c = 0; c < 80; ++c) std::copy_n(joined.begin() + c * length + length - 2, 2, mel_tail.begin() + c * 2);
    for (float& v : joined) v = (v + 1.f) * .5f;
    Feed feed; feed.floats["mel"] = {{1, 80, length}, std::move(joined)};
    auto outputs = vocos.Run(feed);
    auto wave = Copy(outputs[0]).values;
    if (wave.size() < 320) throw std::runtime_error("Invalid vocoder output");
    if (!wav_tail.empty()) for (int i = 0; i < 160; ++i) {
      float up = static_cast<float>(i) / 159.f;
      wave[i] = wav_tail[i] * (1.f - up) + wave[i] * up;
    }
    wav_tail.assign(wave.end() - 160, wave.end());
    wave.resize(wave.size() - 160);
    return wave;
  }

  std::vector<float> ProcessRaw(const float* input, int count) {
    if (count <= 0 || count > 2560) throw std::invalid_argument("Expected at most 2560 samples");
    Append(bn, Encode(input, count));
    std::vector<float> out;
    while (bn.size() >= 16 * 256) {
      Append(out, Generate(std::vector<float>(bn.begin(), bn.begin() + 16 * 256)));
      bn.erase(bn.begin(), bn.begin() + 12 * 256);
    }
    return out;
  }
  std::vector<float> Process(const float* input, int count) {
    if (count <= 0 || count > 2560) throw std::invalid_argument("Expected at most 2560 samples");
    if (!input_gate) return ProcessRaw(input, count);
    auto gated = input_gate->Process(input, count);
    if (gated.audio.empty()) return {};
    return ProcessRaw(gated.audio.data(), gated.audio.size());
  }
  std::vector<float> Flush() {
    std::vector<float> out;
    if (input_gate) {
      auto tail = input_gate->Finish();
      if (!tail.audio.empty()) Append(out, ProcessRaw(tail.audio.data(), tail.audio.size()));
    }
    while (bn.size() >= 12 * 256) {
      int take = std::min<int>(16 * 256, bn.size());
      std::vector<float> cond(bn.begin(), bn.begin() + take);
      if (take == 12 * 256) for (int i = 0; i < 4; ++i) cond.insert(cond.end(), bn.end() - 256, bn.end());
      bn.erase(bn.begin(), bn.begin() + 12 * 256);
      Append(out, Generate(cond));
    }
    if (!bn.empty()) {
      std::vector<float> cond;
      for (int i = 0; i < 16; ++i) cond.insert(cond.end(), bn.end() - 256, bn.end());
      std::copy(bn.begin(), bn.end(), cond.begin()); bn.clear(); Append(out, Generate(cond));
    }
    Append(out, wav_tail); wav_tail.clear();
    return out;
  }
};
Engine::Engine(const std::string& path, int threads) : Engine(path, path, threads) {}
Engine::Engine(const std::string& shared, const std::string& voice, int threads)
    : impl_(std::make_unique<Impl>(shared, voice, threads)) {}
Engine::~Engine() = default;
void Engine::Reset() { impl_->Reset(); }
std::vector<float> Engine::Process(const float* data, int count) { return impl_->Process(data, count); }
std::vector<float> Engine::Flush() { return impl_->Flush(); }
void Engine::SetTestNoise(std::vector<float> noise) { impl_->test_noise = std::move(noise); impl_->noise_pos = 0; }
void Engine::SetInputGate(const std::string& model) {
  if (model.empty()) impl_->input_gate.reset();
  else impl_->input_gate = std::make_unique<InputGate>(model.c_str());
}
}
