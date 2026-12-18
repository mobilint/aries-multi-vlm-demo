"""Static startup regression checks; no vLLM, model downloads, or NPU required."""
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class StartupDefaultsTest(unittest.TestCase):
    def test_one_engine_drives_the_three_cards(self):
        start = (ROOT / "backend_vlm/start.sh").read_text()
        match = re.search(r"^\s*MODEL_CONFIG='([^']+)'$", start, re.MULTILINE)
        self.assertIsNotNone(match, "Default loader config not found")
        config = json.loads(match.group(1))
        # Without a batch size vllm-mblt takes the release's batch per card (3 x 16) and one
        # vision model per card; an explicit max_batch_size would be the total across cards.
        self.assertNotIn("max_batch_size", config)
        self.assertEqual(config["dev_no"], [1, 2, 3])
        self.assertEqual(config["encoder_images_per_step"], 3)
        # A token budget would win over the image budget.
        self.assertNotIn("encoder_input_tokens_per_step", config)
        self.assertIn('${DATA_PARALLEL[@]+"${DATA_PARALLEL[@]}"}', start)
        # Compose leaves the config to start.sh unless the operator sets one.
        compose = (ROOT / "docker-compose.yml").read_text()
        self.assertIn('VLLM_MODEL_LOADER_EXTRA_CONFIG: "${VLLM_MODEL_LOADER_EXTRA_CONFIG:-}"', compose)

    def test_model_parallelism_and_pixel_defaults_remain_unchanged(self):
        for relative in ("backend_vlm/start.sh", "docker-compose.yml"):
            with self.subTest(path=relative):
                source = (ROOT / relative).read_text()
                for setting, value in (
                    ("VLLM_MODEL", "mobilint/Qwen3-VL-4B-Instruct-Batch16"),
                    ("VLLM_DATA_PARALLEL_SIZE", "1"),
                    ("VLLM_MAX_PIXELS", "230400"),
                ):
                    self.assertIn("${" + setting + ":-" + value + "}", source)

    def test_backend_installs_the_bundled_wheels(self):
        dockerfile = (ROOT / "backend_vlm/backend.Dockerfile").read_text()
        self.assertIn("COPY wheels/*.whl ./wheels/", dockerfile)
        self.assertIn("uv pip install --system -r pyproject.toml ./wheels/*.whl", dockerfile)
        wheels = sorted(path.name.split("-")[0] for path in (ROOT / "backend_vlm/wheels").glob("*.whl"))
        self.assertEqual(wheels, ["transformers_mblt", "vllm_mblt"])

    def test_prefix_caching_defaults_off_for_16gb_hosts(self):
        start = (ROOT / "backend_vlm/start.sh").read_text()
        self.assertIn('case "${VLLM_ENABLE_PREFIX_CACHING:-0}" in', start)
        self.assertIn('0) PREFIX_CACHING="--no-enable-prefix-caching"', start)
        compose = (ROOT / "docker-compose.yml").read_text()
        self.assertIn("${VLLM_ENABLE_PREFIX_CACHING:-0}", compose)

    def test_memory_settings_measured_on_the_demo_host(self):
        # Each of these removed GBs of host memory or unbounded growth; see README "Host memory".
        start = (ROOT / "backend_vlm/start.sh").read_text()
        self.assertIn("--api-server-count 1 --mm-processor-cache-gb 0", start)
        server = (ROOT / "backend_vlm/src/server.py").read_text()
        self.assertIn("ping_timeout=20,", server)
        self.assertIn("ping_interval=25,", server)
        vision = (ROOT / "backend_vision/vision.Dockerfile").read_text()
        self.assertIn("LD_PRELOAD=/workspace/build/src/decoder_threads/libdecoder_threads.so", vision)
        self.assertIn("VISION_DECODER_THREADS=1", vision)
        frontend = (ROOT / "frontend/frontend.Dockerfile").read_text()
        self.assertIn('CMD ["node", "server.js"]', frontend)
        compose = (ROOT / "docker-compose.yml").read_text()
        self.assertNotIn("npm run dev", frontend + compose)
        self.assertNotIn("./frontend:/app", compose)
        self.assertEqual((ROOT / "docker-compose.yml").read_text().count('MALLOC_ARENA_MAX: "2"'), 2)

    def test_run_script_does_not_rebuild_images(self):
        # A rebuild needs network; the demo must start offline from the update.sh images.
        commands = [line.strip() for line in (ROOT / "run.sh").read_text().splitlines()
                    if line.strip().startswith("docker compose up")]
        self.assertEqual(len(commands), 1)
        self.assertNotIn("--build", commands[0])


if __name__ == "__main__":
    unittest.main()
