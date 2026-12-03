import json, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import kaggle_clip as kc

LEGACY, TOKEN = "0123456789abcdef" * 2, "KGAT_fake-test-token"


class Auth(unittest.TestCase):
    def test_old_key_and_new_token_are_both_supported(self):
        e, kind = kc.auth_env({"KAGGLE_USERNAME": "u", "KAGGLE_KEY": LEGACY})
        self.assertEqual((kind, e.get("KAGGLE_KEY"), e.get("KAGGLE_API_TOKEN")), ("legacy key", LEGACY, None))
        e, kind = kc.auth_env({"KAGGLE_USERNAME": "u", "KAGGLE_KEY": TOKEN})
        self.assertEqual((kind, e.get("KAGGLE_KEY"), e.get("KAGGLE_API_TOKEN")), ("API token", None, TOKEN))

    def test_missing_secret_is_a_clear_failure(self):
        for env in ({}, {"KAGGLE_USERNAME": "u"}, {"KAGGLE_KEY": TOKEN}):
            with self.assertRaises(kc.Fail):
                kc.auth_env(env)


class Run(unittest.TestCase):
    def go(self, statuses, size=50_000, key=TOKEN):
        self.calls, self.tmp = [], tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        it = iter(statuses)

        def call(args, env):
            self.calls.append(args)
            if args == ["quota"]:
                raise kc.Fail("no such command")
            if args[1] == "status":
                return 'u/dashx-clip-test has status "%s"' % next(it)
            if args[1] == "output" and size:
                (Path(args[args.index("-p") + 1]) / "clip.mp4").write_bytes(b"x" * size)
            return "Kernel version 1 successfully pushed."

        return kc.run(Path(self.tmp.name), {"KAGGLE_USERNAME": "u", "KAGGLE_KEY": key}, call=call, sleep=lambda s: None)

    def test_one_push_wait_and_download(self):
        clip = self.go(["KernelWorkerStatus.QUEUED", "KernelWorkerStatus.RUNNING", "KernelWorkerStatus.COMPLETE"])
        self.assertEqual(clip.name, "clip.mp4")
        self.assertEqual([c[1] for c in self.calls if c[0] == "kernels"], ["push", "status", "status", "status", "output"])
        self.assertIn("NvidiaTeslaT4", next(c for c in self.calls if c[:2] == ["kernels", "push"]))

    def test_failed_run_and_missing_clip_are_red(self):
        with self.assertRaises(kc.Fail):
            self.go(["KernelWorkerStatus.ERROR"])
        with self.assertRaises(kc.Fail):
            self.go(["complete"], size=0)

    def test_the_notebook_folder_is_private_and_carries_no_credential(self):
        self.go(["complete"])
        folder = Path(self.tmp.name) / "kernel"
        meta = json.loads((folder / "kernel-metadata.json").read_text(encoding="utf-8"))
        self.assertEqual((meta["is_private"], meta["enable_gpu"]), ("true", "true"))
        for f in folder.iterdir():
            self.assertNotIn(TOKEN, f.read_text(encoding="utf-8"))

    def test_the_notebook_gets_the_reference_of_the_running_commit(self):
        url = kc.ref_url({"GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": "abc123"})
        self.assertEqual(url, "https://raw.githubusercontent.com/o/r/abc123/reelfactory/assets/bruno_bhai_ref.png")
        with tempfile.TemporaryDirectory() as d:
            src = (kc.build(Path(d), "u", url) / "clip_kernel.py").read_text(encoding="utf-8")
        self.assertIn('REF_URL = "%s"' % url, src)
        self.assertTrue((Path(__file__).resolve().parents[1] / kc.REF_PATH).exists())

    def test_credentials_are_scrubbed_from_cli_output(self):
        self.assertEqual(kc.scrub("bad " + TOKEN, {"KAGGLE_API_TOKEN": TOKEN}), "bad ***")


class Kernel(unittest.TestCase):
    """The notebook is executed with fake torch / diffusers: no GPU, no download. Checks the memory settings and that quality settings did not move."""
    def go(self):
        import types
        from unittest import mock
        self.log, kw = [], {}
        log = self.log

        class Pipe:
            def __init__(s):
                s.vae = types.SimpleNamespace(enable_tiling=lambda: log.append("tiling"))

            @staticmethod
            def from_pretrained(*a, **k):
                return Pipe()

            def enable_sequential_cpu_offload(s):
                log.append("sequential")

            def enable_model_cpu_offload(s):
                log.append("model")

            def __call__(s, **k):
                kw.update(k)
                return types.SimpleNamespace(frames=[["f"]])

        cuda = types.SimpleNamespace(is_available=lambda: True, get_device_name=lambda i: "fake", reset_peak_memory_stats=lambda: None,
                                     max_memory_allocated=lambda: 0, max_memory_reserved=lambda: 0,
                                     get_device_properties=lambda i: types.SimpleNamespace(total_memory=0))
        torch = types.SimpleNamespace(cuda=cuda, bfloat16="bf16", Generator=lambda d: types.SimpleNamespace(manual_seed=lambda n: (d, n)))
        img = types.SimpleNamespace(convert=lambda m: img, save=lambda p: None)
        mods = {"torch": torch, "diffusers": types.SimpleNamespace(LTXImageToVideoPipeline=Pipe),
                "diffusers.utils": types.SimpleNamespace(export_to_video=lambda *a, **k: None, load_image=lambda u: img),
                "PIL": types.SimpleNamespace(Image=types.SimpleNamespace(LANCZOS=1), ImageOps=types.SimpleNamespace(fit=lambda *a: img))}
        old = os.getcwd()
        env = dict(os.environ)
        env.pop("PYTORCH_CUDA_ALLOC_CONF", None)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(sys.modules, mods), mock.patch("subprocess.run"), mock.patch.dict(os.environ, env, clear=True):
            os.chdir(d)
            try:
                exec(compile(kc.KERNEL.read_text(encoding="utf-8"), "clip_kernel.py", "exec"), {"__name__": "kernel"})
                self.info = json.loads(Path("clip.json").read_text(encoding="utf-8"))
                self.alloc = os.environ.get("PYTORCH_CUDA_ALLOC_CONF")
            finally:
                os.chdir(old)
        return kw

    def test_low_memory_settings_are_on(self):
        self.go()
        self.assertEqual(self.log, ["sequential", "tiling"])                    # never together with model offload
        self.assertEqual(self.alloc, "expandable_segments:True")
        self.assertEqual((self.info["ok"], self.info["offload"]), (True, "sequential"))

    def test_quality_settings_are_unchanged(self):
        kw = self.go()
        self.assertEqual((kw["width"], kw["height"], kw["num_frames"], kw["num_inference_steps"]), (480, 832, 73, 30))
        self.assertEqual((kw["decode_timestep"], kw["decode_noise_scale"]), (0.05, 0.025))

    def test_the_random_generator_is_on_the_gpu(self):
        self.assertEqual(self.go()["generator"], ("cuda", 7))                   # the decode noise step refuses a CPU generator


if __name__ == "__main__":
    unittest.main()
