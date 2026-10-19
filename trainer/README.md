# ReKoe Local Trainer
  
  Local audio preparation, held-out MeanVC2 target fine-tuning and Android voice-pack export.
  Prepare the CUDA environment, pinned upstream checkout, pretrained weights and
  shared Android assets as described in ../spike/README.md.
  
  Install trainer/requirements.txt into the research environment. Check prerequisites
  with `.venv/bin/python trainer/pipeline.py --check`.
  
  Prepared work directories contain job.json with an id, name and files list
  of slot/name pairs, plus input/<slot>.<extension> audio files. Run
  `.venv/bin/python trainer/pipeline.py --work /private/training-run`.
  The output is result.voicepack.zip. Interruptions do not resume progress.
  
  Use clean single-speaker audio with at least three minutes of usable speech,
  up to thirty minutes total. Registration, train and validation clips are disjoint.
  The trainer uses 80 epochs, FP32 and held-out EMA selection including step zero.
  Export verifies ONNX parity and exact shared-model hashes before packaging.
  Keep target material, intermediate weights and generated packs outside Git.
  