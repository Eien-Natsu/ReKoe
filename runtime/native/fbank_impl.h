// Native kaldi-fbank (25/10ms, 80 bins, snip_edges, dither=0) — reusable impl.
// Validated against torchaudio golden on-device (maxabs 4.4e-5). Self-contained:
// only libm; the 80x257 mel matrix is a static constant you load once.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

namespace vc {

constexpr int kWinLen = 400, kHop = 160, kNfft = 512, kNumBins = 80, kSpecBins = 257;

// iterative radix-2 complex FFT, in-place, size must be a power of two
inline void FFT(double *re, double *im, int n) {
  for (int i = 1, j = 0; i < n; i++) {
    int bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) {
      std::swap(re[i], re[j]);
      std::swap(im[i], im[j]);
    }
  }
  for (int len = 2; len <= n; len <<= 1) {
    double ang = -2.0 * M_PI / len;
    for (int i = 0; i < n; i += len) {
      for (int k = 0; k < len / 2; k++) {
        double wr = std::cos(ang * k), wi = std::sin(ang * k);
        double ur = re[i + k], ui = im[i + k];
        double vr = re[i + k + len / 2] * wr - im[i + k + len / 2] * wi;
        double vi = re[i + k + len / 2] * wi + im[i + k + len / 2] * wr;
        re[i + k] = ur + vr;
        im[i + k] = ui + vi;
        re[i + k + len / 2] = ur - vr;
        im[i + k + len / 2] = ui - vi;
      }
    }
  }
}

class Fbank {
 public:
  // mel_mat: 80*257 floats (export from torchaudio via fbank_ref.py)
  explicit Fbank(const std::vector<float> &mel_mat) : mel_mat_(mel_mat) {
    for (int i = 0; i < kWinLen; i++) {
      double h = 0.5 - 0.5 * std::cos(2.0 * M_PI * i / (kWinLen - 1));
      povey_[i] = (float)std::pow(h, 0.85);
    }
  }

  // wav: int16-scaled float waveform; out gets n_frames*80 log-mel values.
  // Returns frame count. `out` must have capacity 1+(n-400)/160 frames * 80.
  int Compute(const float *wav, int n, std::vector<float> &out) {
    if (n < kWinLen) { out.clear(); return 0; }
    int n_frames = 1 + (n - kWinLen) / kHop;
    out.resize((size_t)n_frames * kNumBins);
    const float eps = 1.19209290e-07f;  // FLT_EPSILON, matches torchaudio
    double re[kNfft], im[kNfft], power[kSpecBins];
    for (int t = 0; t < n_frames; t++) {
      const float *frame = wav + (size_t)t * kHop;
      double mean = 0;
      for (int i = 0; i < kWinLen; i++) mean += frame[i];
      mean /= kWinLen;
      for (int i = 0; i < kNfft; i++) {
        double v = 0.0;
        if (i < kWinLen) {
          v = frame[i] - mean;
          int j = (i > 0) ? i - 1 : 0;  // replicate pad: j=0 uses itself
          v -= 0.97 * (frame[j] - mean);
          v *= povey_[i];
        }
        re[i] = v;
        im[i] = 0;
      }
      FFT(re, im, kNfft);
      for (int k = 0; k < kSpecBins; k++)
        power[k] = re[k] * re[k] + im[k] * im[k];
      float *dst = out.data() + (size_t)t * kNumBins;
      for (int b = 0; b < kNumBins; b++) {
        double e = 0;
        const float *row = mel_mat_.data() + (size_t)b * kSpecBins;
        for (int k = 0; k < kSpecBins; k++) e += row[k] * power[k];
        dst[b] = std::log(std::max(e, (double)eps));
      }
    }
    return n_frames;
  }

 private:
  std::vector<float> mel_mat_;
  float povey_[kWinLen];
};

}  // namespace vc
