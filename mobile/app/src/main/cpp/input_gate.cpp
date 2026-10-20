#include "input_gate.h"
#include <onnxruntime_cxx_api.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>

namespace rekoe {
namespace {
constexpr int kFrame = 512, kDelay = 1024, kHold = 1536;
void Append(GateAudio& dst, GateAudio src) {
  dst.audio.insert(dst.audio.end(), src.audio.begin(), src.audio.end());
  dst.gain.insert(dst.gain.end(), src.gain.begin(), src.gain.end());
  dst.scores.insert(dst.scores.end(), src.scores.begin(), src.scores.end());
}
}

void SpeechGate::Reset() {
  audio_.clear(); mask_.clear(); gain_ = 0; remaining_ = 0; active_ = finished_ = false;
}
GateAudio SpeechGate::Emit(int count) {
  GateAudio out;
  out.audio.reserve(count); out.gain.reserve(count);
  for (int i = 0; i < count; ++i) {
    gain_ = mask_[i] ? std::min(1., gain_ + 1./80) : std::max(0., gain_ - 1./80);
    float gain = static_cast<float>(gain_);
    out.audio.push_back(audio_[i] * gain); out.gain.push_back(gain);
  }
  audio_.erase(audio_.begin(), audio_.begin() + count);
  mask_.erase(mask_.begin(), mask_.begin() + count);
  return out;
}
GateAudio SpeechGate::Push(const float* audio, int count, float score) {
  if (finished_ || count <= 0 || count > kFrame || !std::isfinite(score) || score < 0 || score > 1)
    throw std::invalid_argument("Invalid speech gate frame");
  for (int i = 0; i < count; ++i) if (!std::isfinite(audio[i])) throw std::invalid_argument("Nonfinite input audio");
  const bool detected = score >= (active_ ? .35 : .5);
  const int start = audio_.size();
  audio_.insert(audio_.end(), audio, audio + count);
  mask_.resize(audio_.size(), 0);
  if (detected) {
    std::fill(mask_.begin() + (active_ ? start : std::max(0, start - kDelay)), mask_.end(), 1);
    remaining_ = kHold;
  } else {
    int kept = std::min(remaining_, count);
    std::fill(mask_.begin() + start, mask_.begin() + start + kept, 1);
    remaining_ -= kept;
  }
  active_ = detected || remaining_ > 0;
  return Emit(std::max(0, static_cast<int>(audio_.size()) - kDelay));
}
GateAudio SpeechGate::Finish() {
  if (finished_) throw std::logic_error("Speech gate already finished");
  finished_ = true;
  return Emit(audio_.size());
}

struct InputGate::Impl {
  Ort::Env env{ORT_LOGGING_LEVEL_ERROR, "rekoe-input"};
  Ort::Session session;
  SpeechGate gate;
  std::array<float, 256> state{};
  std::array<float, 64> context{};
  std::vector<float> pending;
  bool finished = false;
  explicit Impl(const char* model) : session([&]() {
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(1); options.SetInterOpNumThreads(1);
    options.AddConfigEntry("session.intra_op.allow_spinning", "0");
    return Ort::Session(env, model, options);
  }()) { }
  GateAudio Frame(const float* audio, int count) {
    std::array<float, 576> joined{};
    std::copy(context.begin(), context.end(), joined.begin());
    std::copy_n(audio, count, joined.begin() + 64);
    const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    const std::array<int64_t, 2> input_shape{1, 576};
    const std::array<int64_t, 3> state_shape{2, 1, 128};
    int64_t rate = 16000;
    std::array<Ort::Value, 3> inputs{
      Ort::Value::CreateTensor<float>(memory, joined.data(), joined.size(), input_shape.data(), input_shape.size()),
      Ort::Value::CreateTensor<float>(memory, state.data(), state.size(), state_shape.data(), state_shape.size()),
      Ort::Value::CreateTensor<int64_t>(memory, &rate, 1, nullptr, 0)};
    const char* names[]{"input", "state", "sr"};
    const char* outputs[]{"output", "stateN"};
    auto result = session.Run(Ort::RunOptions{nullptr}, names, inputs.data(), inputs.size(), outputs, 2);
    if (result[0].GetTensorTypeAndShapeInfo().GetElementCount() != 1 ||
        result[1].GetTensorTypeAndShapeInfo().GetElementCount() != state.size())
      throw std::runtime_error("Unexpected Silero tensor contract");
    float score = result[0].GetTensorData<float>()[0];
    std::copy_n(result[1].GetTensorData<float>(), state.size(), state.begin());
    std::copy(joined.end() - 64, joined.end(), context.begin());
    auto out = gate.Push(audio, count, score);
    out.scores.push_back(score);
    return out;
  }
};
InputGate::InputGate(const char* model) : impl_(std::make_unique<Impl>(model)) { }
InputGate::~InputGate() = default;
void InputGate::Reset() {
  impl_->gate.Reset(); impl_->state.fill(0); impl_->context.fill(0);
  impl_->pending.clear(); impl_->finished = false;
}
GateAudio InputGate::Process(const float* audio, int count) {
  auto& p = *impl_;
  if (p.finished || count <= 0 || count > 2560) throw std::invalid_argument("Invalid input gate block");
  for (int i = 0; i < count; ++i) if (!std::isfinite(audio[i])) throw std::invalid_argument("Nonfinite input audio");
  p.pending.insert(p.pending.end(), audio, audio + count);
  GateAudio out;
  size_t used = 0;
  while (p.pending.size() - used >= kFrame) {
    Append(out, p.Frame(p.pending.data() + used, kFrame)); used += kFrame;
  }
  p.pending.erase(p.pending.begin(), p.pending.begin() + used);
  return out;
}
GateAudio InputGate::Finish() {
  auto& p = *impl_;
  if (p.finished) throw std::logic_error("Input gate already finished");
  p.finished = true;
  GateAudio out;
  if (!p.pending.empty()) { Append(out, p.Frame(p.pending.data(), p.pending.size())); p.pending.clear(); }
  Append(out, p.gate.Finish());
  return out;
}
}
