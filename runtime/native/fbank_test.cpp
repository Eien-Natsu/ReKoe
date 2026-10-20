// Standalone validation of fbank_impl.h against a torchaudio golden case
// exported by fbank_ref.py. Usage: ./fbank_test <feeds_dir>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "fbank_impl.h"

namespace {

std::vector<float> ReadF32(const char *path, size_t expect) {
  std::FILE *f = std::fopen(path, "rb");
  if (!f) { std::fprintf(stderr, "cannot open %s\n", path); std::exit(1); }
  std::vector<float> v(expect);
  if (std::fread(v.data(), 4, expect, f) != expect) {
    std::fprintf(stderr, "short read %s\n", path);
    std::exit(1);
  }
  std::fclose(f);
  return v;
}

}  // namespace

int main(int argc, char **argv) {
  if (argc < 2) { std::fprintf(stderr, "usage: %s <feeds_dir>\n", argv[0]); return 1; }
  std::string dir = argv[1];

  std::FILE *df = std::fopen((dir + "/fbank_case/wav.dims").c_str(), "r");
  int n = 0;
  if (!df || std::fscanf(df, "%d", &n) != 1 || n <= 0) {
    std::fprintf(stderr, "bad wav.dims\n");
    return 1;
  }
  std::fclose(df);

  std::vector<float> wav = ReadF32((dir + "/fbank_case/wav.f32").c_str(), n);
  std::vector<float> mel_mat = ReadF32((dir + "/mel_matrix.f32").c_str(),
                                       (size_t)vc::kNumBins * vc::kSpecBins);

  vc::Fbank fbank(mel_mat);
  std::vector<float> out;
  int frames = fbank.Compute(wav.data(), n, out);

  std::vector<float> expect = ReadF32(
      (dir + "/fbank_case/expected.f32").c_str(), out.size());
  double worst = 0;
  for (size_t i = 0; i < out.size(); i++)
    worst = std::max(worst, (double)std::fabs(out[i] - expect[i]));
  std::printf("{\"fbank_frames\":%d,\"maxabs\":%.3e,\"result\":\"%s\"}\n",
              frames, worst, worst < 1e-3 ? "PASS" : "FAIL");
  return worst < 1e-3 ? 0 : 1;
}
