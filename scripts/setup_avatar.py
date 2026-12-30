"""Install official, unmodified ZEN resources outside this repository for local use."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import Request, urlopen

SOURCES = {
    "sdk": ("zen-lipsync", "v1.7.0", "ed588448a7fa69b45dfd3ca3969d4dc1e6137336"),
    "tts": ("zen-tts", "v1.4.0", "16b12ff6a3eec71ab0bcc7054b5901f5ff3b25cc"),
    "avatars": (
        "zen-lipsync-avatars",
        "v1.3.0",
        "9c9eebf4f54175a8e39dfd4837addd21b0799d38",
    ),
}
# Unchanged checkouts of these previously pinned commits are upgraded in
# place; modified or unknown checkouts are never overwritten.
PREVIOUS_COMMITS = {
    "sdk": ("ebecdf09261ac137487d9b08d42e8aaeddb2ae98",),
    "tts": (
        "eda96c40f7d811406e1ff908120fa19b787dc53d",
        "34fc2288e682bc87a6fccaf8d158c5c0647adccc",
    ),
    "avatars": ("577fb04aba6e3bf006b39670cf4fd6884ae62266",),
}
# ZEN-TTS 1.4.0 keeps the 1.3.0 voice files; upstream distributes them
# under the v1.3.0 directory (see ZTM_BASE_URL in zen-tts src/version.ts).
MODELS_BASE_URL = "https://tts-models.zenryoku.work/v1.3.0"
MODELS = {
    "marine": "c7bdad381540d33f90aa60b255520051b04d6ce84c66e0fbc8d8ed3cdec3a4dd",
    "hashiro": "17d8f69ae8c45c3390ca06f15f30b7bc15c8be74d76c35ca0b9fe30851895433",
    "kai": "1c9bbd2113900262b8f74dfcfafe2e61fd3a7cf184b91d76edcd96dd4ff6444a",
    "kikka": "81f3068e883f83ac5c0e7a84b6e0b06ca6ef1f0de05e7a136d94bed18845437b",
}


def ensure_source(name, repo, tag, expected_commit, target):
    """Use an exact upstream commit; upgrade only an unchanged checkout of
    a previously pinned release of the same source."""
    if not target.exists():
        subprocess.run(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                tag,
                f"https://github.com/zenryokukikai/{repo}.git",
                str(target),
            ],
            check=True,
        )
    actual = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=target, text=True
    ).strip()
    dirty = subprocess.check_output(
        ["git", "diff", "HEAD", "--"], cwd=target, text=True
    )
    if dirty:
        raise RuntimeError(
            f"Modified upstream resources in {target}; use a fresh directory."
        )
    if actual in PREVIOUS_COMMITS.get(name, ()):
        subprocess.run(
            ["git", "fetch", "--depth", "1", "origin", f"refs/tags/{tag}"],
            cwd=target,
            check=True,
        )
        subprocess.run(
            ["git", "checkout", "--detach", expected_commit], cwd=target, check=True
        )
        actual = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=target, text=True
        ).strip()
    if actual != expected_commit:
        raise RuntimeError(f"Unexpected revision in {target}; use a fresh directory.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory",
        nargs="?",
        default=os.environ.get("UAGAV_ZEN_DIR", str(Path.home() / ".uagav" / "zen")),
    )
    args = parser.parse_args()
    root = Path(args.directory).expanduser().resolve()
    repository = Path(__file__).resolve().parents[1]
    if root.is_relative_to(repository):
        parser.error(
            "Install resources outside the repository to prevent redistribution."
        )
    npm = shutil.which("npm")
    if not npm or not shutil.which("git"):
        parser.error(
            "Git and Node.js/npm are required (upstream recommends Node 26.12.1+)."
        )
    print(
        "Installing ZEN-LipSync 1.7.0 / ZEN-TTS 1.4.0 for local use only; "
        "no redistribution or modification.",
        flush=True,
    )
    print(
        "Terms: https://github.com/zenryokukikai/zen-lipsync/blob/v1.7.0/LICENSE.md",
        flush=True,
    )
    print(
        "Terms: https://github.com/zenryokukikai/zen-tts/blob/v1.4.0/LICENSE.md",
        flush=True,
    )
    root.mkdir(parents=True, exist_ok=True)
    for name, (repo, tag, commit) in SOURCES.items():
        target = root / name
        ensure_source(name, repo, tag, commit, target)
        if name != "avatars":
            subprocess.run(
                [
                    npm,
                    "install",
                    "--ignore-scripts",
                    "--legacy-peer-deps",
                    "--no-package-lock",
                ],
                cwd=target,
                check=True,
            )
            subprocess.run([npm, "run", "build"], cwd=target, check=True)
    models = root / "models"
    models.mkdir(exist_ok=True)
    for voice, expected in MODELS.items():
        target = models / f"{voice}.ztm"
        if (
            target.exists()
            and hashlib.sha256(target.read_bytes()).hexdigest() == expected
        ):
            continue
        # Publish only verified complete downloads; do not leave partial models ready.
        with tempfile.NamedTemporaryFile(dir=models, delete=False) as output:
            temporary = Path(output.name)
            try:
                with urlopen(
                    Request(
                        f"{MODELS_BASE_URL}/{voice}.ztm",
                        headers={"User-Agent": "uagav/0.1"},
                    ),
                    timeout=60,
                ) as source:
                    shutil.copyfileobj(source, output)
                output.close()
                if hashlib.sha256(temporary.read_bytes()).hexdigest() != expected:
                    raise RuntimeError(f"Model checksum mismatch: {voice}")
                temporary.replace(target)
            finally:
                output.close()  # Windows cannot unlink an open temporary file.
                temporary.unlink(missing_ok=True)
    print(f"Ready: {root}. Start uagav and open Voice & avatar.")


if __name__ == "__main__":
    main()
