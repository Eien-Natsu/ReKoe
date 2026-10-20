#include "engine.h"
#include <jni.h>
#include <cstdint>
#include <exception>
#include <stdexcept>

namespace {
void Error(JNIEnv* env, const std::exception& e) {
  env->ThrowNew(env->FindClass("java/lang/IllegalStateException"), e.what());
}
jfloatArray Array(JNIEnv* env, const std::vector<float>& values) {
  auto result = env->NewFloatArray(values.size());
  if (result) env->SetFloatArrayRegion(result, 0, values.size(), values.data());
  return result;
}
}
extern "C" JNIEXPORT jlong JNICALL Java_org_eien_rekoe_NativeEngine_create(JNIEnv* env, jclass, jstring folder, jint threads) {
  const char* text = env->GetStringUTFChars(folder, nullptr);
  std::string path(text); env->ReleaseStringUTFChars(folder, text);
  try { return reinterpret_cast<jlong>(new rekoe::Engine(path, threads)); }
  catch (const std::exception& e) { Error(env, e); return 0; }
}
extern "C" JNIEXPORT void JNICALL Java_org_eien_rekoe_NativeEngine_destroy(JNIEnv*, jclass, jlong handle) {
  delete reinterpret_cast<rekoe::Engine*>(handle);
}
extern "C" JNIEXPORT jlong JNICALL Java_org_eien_rekoe_NativeEngine_createVoice(JNIEnv* env, jclass, jstring shared, jstring voice, jint threads) {
  const char* text = env->GetStringUTFChars(shared, nullptr);
  std::string sharedPath(text); env->ReleaseStringUTFChars(shared, text);
  text = env->GetStringUTFChars(voice, nullptr);
  std::string voicePath(text); env->ReleaseStringUTFChars(voice, text);
  try { return reinterpret_cast<jlong>(new rekoe::Engine(sharedPath, voicePath, threads)); }
  catch (const std::exception& e) { Error(env, e); return 0; }
}
extern "C" JNIEXPORT void JNICALL Java_org_eien_rekoe_NativeEngine_reset(JNIEnv* env, jclass, jlong handle) {
  try { reinterpret_cast<rekoe::Engine*>(handle)->Reset(); } catch (const std::exception& e) { Error(env, e); }
}
extern "C" JNIEXPORT void JNICALL Java_org_eien_rekoe_NativeEngine_inputGate(JNIEnv* env, jclass, jlong handle, jstring model) {
  const char* text = env->GetStringUTFChars(model, nullptr);
  std::string path(text); env->ReleaseStringUTFChars(model, text);
  try { reinterpret_cast<rekoe::Engine*>(handle)->SetInputGate(path); }
  catch (const std::exception& e) { Error(env, e); }
}
extern "C" JNIEXPORT jfloatArray JNICALL Java_org_eien_rekoe_NativeEngine_process(JNIEnv* env, jclass, jlong handle, jshortArray input, jint count) {
  try {
    if (count < 1 || count > 2560 || count > env->GetArrayLength(input)) throw std::invalid_argument("Invalid input length");
    std::vector<int16_t> pcm(count); env->GetShortArrayRegion(input, 0, count, pcm.data());
    std::vector<float> samples(count);
    for (int i = 0; i < count; ++i) samples[i] = pcm[i] / 32768.f;
    return Array(env, reinterpret_cast<rekoe::Engine*>(handle)->Process(samples.data(), count));
  } catch (const std::exception& e) { Error(env, e); return nullptr; }
}
extern "C" JNIEXPORT jfloatArray JNICALL Java_org_eien_rekoe_NativeEngine_flush(JNIEnv* env, jclass, jlong handle) {
  try { return Array(env, reinterpret_cast<rekoe::Engine*>(handle)->Flush()); }
  catch (const std::exception& e) { Error(env, e); return nullptr; }
}
extern "C" JNIEXPORT void JNICALL Java_org_eien_rekoe_NativeEngine_testNoise(JNIEnv* env, jclass, jlong handle, jfloatArray input) {
  std::vector<float> noise(env->GetArrayLength(input)); env->GetFloatArrayRegion(input, 0, noise.size(), noise.data());
  reinterpret_cast<rekoe::Engine*>(handle)->SetTestNoise(std::move(noise));
}
