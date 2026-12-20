import errno
import fcntl
import os
import pty
import re
import select
import shlex
import struct
import subprocess
import tempfile
import termios
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def without_colors(text):
    return re.sub(r"\033\[[0-9;]*m", "", text)


class ColorDirTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.binary = Path(cls.build.name) / "c"
        subprocess.run(
            ["g++", "-std=c++17", "-Wall", "-Wextra", "-pedantic",
             str(ROOT / "c.cpp"), "-o", str(cls.binary)],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.env = dict(os.environ, LC_ALL="C.UTF-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_c(self, *args):
        return subprocess.run(
            [str(self.binary), *map(str, args)], capture_output=True,
            text=True, env=self.env, timeout=5,
        )

    def fake_curl(self, response, exit_code=0):
        executable = self.directory / "curl"
        executable.write_text(
            "#!/bin/sh\n"
            "printf '%s\\n' \"$@\" > \"$CURL_ARGS_FILE\"\n"
            f"printf '%s' {shlex.quote(response)}\n"
            f"exit {exit_code}\n"
        )
        executable.chmod(0o755)
        self.env["PATH"] = str(self.directory)
        self.env["CURL_ARGS_FILE"] = str(self.directory / "curl-args")

    def help_on_terminal(self, width, height=24):
        return self.terminal_output(width, ["-h"], height)

    def terminal_output(self, width, args, height=24):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
        process = subprocess.Popen(
            [str(self.binary), *map(str, args)], stdin=subprocess.DEVNULL,
            stdout=slave, stderr=slave, env=self.env,
        )
        os.close(slave)
        try:
            data = b""
            while True:
                ready, _, _ = select.select([master], [], [], 5)
                self.assertTrue(ready, "help output timed out")
                try:
                    chunk = os.read(master, 4096)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                data += chunk
            self.assertEqual(process.wait(timeout=5), 0)
            return without_colors(data.decode("utf-8")).replace("\r\n", "\n")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_recursive_pattern_searches_unmatched_directories(self):
        nested = self.directory / "unmatched" / "another"
        nested.mkdir(parents=True)
        (nested / "found.txt").write_text("12345")
        (nested / "ignored.log").write_text("ignored")
        (nested / "folder.txt").mkdir()
        (self.directory / "empty").mkdir()
        (self.directory / "no-match").mkdir()
        (self.directory / "no-match" / "ignored.log").touch()
        result = self.run_c("-r", "-l", self.directory, "*.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("found.txt", result.stdout)
        self.assertIn("folder.txt", result.stdout)
        self.assertNotIn("ignored.log", result.stdout)
        self.assertIn(f"{nested}:", result.stdout)
        self.assertNotIn(f"{self.directory / 'unmatched'}:", result.stdout)
        self.assertNotIn(f"{nested / 'folder.txt'}:", result.stdout)
        self.assertNotIn(f"{self.directory / 'empty'}:", result.stdout)
        self.assertNotIn(f"{self.directory / 'no-match'}:", result.stdout)
        self.assertIn("Total: Files: 1 | Dirs: 1 | Size: 5 B", without_colors(result.stdout))

    def test_only_root_swap_img_uses_regular_file_icon(self):
        (self.directory / "swap.img").touch()
        (self.directory / "disk.img").touch()
        result = self.run_c("-l", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(without_colors(result.stdout), r"(?m)^🎁 swap\.img\s")
        self.assertRegex(without_colors(result.stdout), r"(?m)^🎁 disk\.img\s")

        harness = Path(self.build.name) / "swap-category-test"
        source = r'''
#define main colordir_program_main
#include "c.cpp"
#undef main
int main(int argc, char* argv[]) {
    if (argc != 2) return 2;
    ErrorReporter errors;
    const auto status = fs::file_status(fs::file_type::regular);
    if (categorizeFile("/swap.img", status, errors) != FileType::Other) return 3;
    if (categorizeFile(fs::path(argv[1]) / "swap.img", status, errors) != FileType::Compressed) return 4;
    if (categorizeFile("/disk.img", status, errors) != FileType::Compressed) return 5;
    fs::current_path("/");
    if (categorizeFile("./swap.img", status, errors) != FileType::Other) return 6;
    return errors.count ? 7 : 0;
}
'''
        subprocess.run(
            ["g++", "-std=c++17", "-I", str(ROOT), "-x", "c++", "-", "-o", str(harness)],
            input=source, text=True, check=True,
        )
        subprocess.run([str(harness), str(self.directory)], check=True)
        if Path("/swap.img").is_file():
            for directory in ("/", "."):
                with self.subTest(directory=directory):
                    result = subprocess.run(
                        [str(self.binary), "-l", directory, "swap.*"],
                        cwd="/", capture_output=True, text=True, env=self.env, timeout=5,
                    )
                    self.assertRegex(without_colors(result.stdout), r"(?m)^📄 swap\.img\s")

    def test_skip_virtual_omits_standard_root_entries(self):
        names = ("proc", "sys", "dev")
        if not all(Path("/", name).exists() for name in names):
            self.skipTest("standard virtual paths are not present")
        normal = self.run_c("-l", "/")
        for flag in ("-v", "--skip-virtual"):
            with self.subTest(flag=flag):
                result = self.run_c(flag, "-l", "/")
                for name in names:
                    self.assertRegex(without_colors(normal.stdout), rf"(?m)^📂 {name}\s")
                    self.assertNotRegex(without_colors(result.stdout), rf"(?m)^📂 {name}\s")

    def test_skip_virtual_rejects_direct_and_symlinked_paths(self):
        if not Path("/proc").is_dir():
            self.skipTest("/proc is not present")
        link = self.directory / "proc-link"
        link.symlink_to("/proc", target_is_directory=True)
        for path in ("/proc", "/proc/self", link):
            with self.subTest(path=path):
                result = self.run_c("-r", "-t", "--skip-virtual", path)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--skip-virtual", result.stderr)
                self.assertNotIn("Total: Files:", result.stdout)

    def test_skip_virtual_keeps_same_named_directories_elsewhere(self):
        for name in ("proc", "sys", "dev"):
            directory = self.directory / name
            directory.mkdir()
            (directory / "item.txt").write_bytes(b"123")
        for flags in (("-l",), ("-t", "-l"), ("-r", "-l"), ("-r", "-t", "-l")):
            with self.subTest(flags=flags):
                normal = self.run_c(*flags, self.directory)
                skipped = self.run_c("-v", *flags, self.directory)
                self.assertEqual(normal.returncode, 0, normal.stderr)
                self.assertEqual(skipped.returncode, 0, skipped.stderr)
                self.assertEqual(skipped.stdout, normal.stdout)

    def test_skip_virtual_during_recursive_and_total_scans(self):
        for name in ("proc", "sys", "dev"):
            directory = self.directory / name
            directory.mkdir()
            (directory / "excluded.txt").write_bytes(b"x" * 100)
            (directory / "broken").symlink_to("missing")
        nested = self.directory / "normal" / "proc"
        nested.mkdir(parents=True)
        (nested / "kept.txt").write_bytes(b"123")
        (self.directory / "normal" / "other.txt").write_bytes(b"1234")
        (self.directory / "root.txt").write_bytes(b"12")

        harness = Path(self.build.name) / "skip-virtual-test"
        source = r'''
#define main colordir_program_main
#include "c.cpp"
#undef main
int main(int argc, char* argv[]) {
    if (argc != 3) return 2;
    std::uintmax_t files = 0, size = 0;
    int dirs = 0;
    ErrorReporter errors;
    Output output(false);
    const std::string mode = argv[2];
    if (mode == "recursive-total") {
        const auto tree = scanRecursiveTotals(argv[1], "*", true, files, dirs, size, errors);
        displayRecursiveTotals(tree, "*", true, false, output);
    } else {
        const bool recursive = mode == "recursive";
        listDirectoryContents(argv[1], "*", recursive, !recursive, true, false, true,
                              files, dirs, size, errors, output);
    }
    std::cout << "\nRESULT " << files << " " << dirs << " " << size << " " << errors.count << "\n";
}
'''
        subprocess.run(
            ["g++", "-std=c++17", "-I", str(ROOT), "-x", "c++", "-", "-o", str(harness)],
            input=source, text=True, check=True,
        )
        for mode, dirs in (("total", 1), ("recursive", 2), ("recursive-total", 2)):
            with self.subTest(mode=mode):
                result = subprocess.run(
                    [str(harness), str(self.directory), mode], capture_output=True,
                    text=True, env=self.env, timeout=5,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertNotIn("excluded.txt", result.stdout)
                self.assertIn(f"RESULT 3 {dirs} 9 0", result.stdout)

    def test_recursive_pattern_with_no_matches_has_no_headings(self):
        nested = self.directory / "parent" / "empty"
        nested.mkdir(parents=True)
        (nested / "other.log").touch()
        result = self.run_c("-r", "-l", self.directory, "*.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(f"{self.directory / 'parent'}:", result.stdout)
        self.assertNotIn(f"{nested}:", result.stdout)
        self.assertIn("Total: Files: 0 | Dirs: 0 | Size: 0 B", without_colors(result.stdout))

    def test_empty_directory_message_in_listing_modes(self):
        for flags in (("-l",), ("-w",), ("-t", "-l"), ("-r", "-t", "-w")):
            with self.subTest(flags=flags):
                result = self.run_c(*flags, self.directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("\033[1;30mZero files or directories\033[0m\n", result.stdout)
                self.assertIn("Files: 0", without_colors(result.stdout))

    def test_recursive_empty_directory_message_follows_visible_heading(self):
        empty = self.directory / "empty"
        empty.mkdir()
        for flags in (("-r", "-l"), ("-r", "-t", "-w")):
            with self.subTest(flags=flags):
                result = self.run_c(*flags, self.directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"{empty}:\nZero files or directories\n", without_colors(result.stdout))
                self.assertEqual(result.stdout.count("Zero files or directories"), 1)

    def test_empty_message_distinguishes_wildcard_misses(self):
        (self.directory / "empty").mkdir()
        (self.directory / "other.log").touch()
        for flags in (("-l",), ("-r", "-l"), ("-r", "-t", "-w")):
            with self.subTest(flags=flags):
                result = self.run_c(*flags, self.directory, "*.txt")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("Zero files or directories", result.stdout)
                self.assertNotIn(f"{self.directory / 'empty'}:", result.stdout)

        result = self.run_c("-l", self.directory / "empty", "*.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Zero files or directories", result.stdout)

    def test_unfiltered_recursion_keeps_empty_directory_headings(self):
        empty = self.directory / "empty"
        empty.mkdir()
        result = self.run_c("-r", "-l", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"{empty}:", result.stdout)
        summary = "Total: Files: 0 | Dirs: 1 | Size: 0 B"
        self.assertIn(f"{'─' * len(summary)}\n{summary}", without_colors(result.stdout))
        self.assertIn(f"\033[1;32m{'─' * len(summary)}\033[0m", result.stdout)
        self.assertIn(f"\033[0;37m{summary}\033[0m", result.stdout)

    def test_summary_separator_width_in_c_locale(self):
        self.env["LC_ALL"] = "C"
        result = self.run_c("-l", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = "Total: Files: 0 | Dirs: 0 | Size: 0 B"
        self.assertIn(f"{'─' * len(summary)}\n{summary}", without_colors(result.stdout))

    def test_sizes_special_files_and_symlink_cycles(self):
        directory = self.directory / "bundle"
        directory.mkdir()
        (directory / "file").write_bytes(b"123")
        (directory / "nested").mkdir()
        (directory / "nested" / "file").write_bytes(b"12345")
        (directory / "link").symlink_to("file")
        (directory / "loop").symlink_to(directory, target_is_directory=True)
        os.mkfifo(self.directory / "pipe")
        result = self.run_c("-t", "-l", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("11 B", result.stdout)
        self.assertIn("Total: Files: 4 (total) | Dirs: 1 | Size: 11 B (total)",
                      without_colors(result.stdout))
        result = self.run_c("-r", "-l", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Total: Files: 4 | Dirs: 3 | Size: 11 B", without_colors(result.stdout))

    def test_directory_totals_respect_wildcards_in_list_and_wide_views(self):
        bundle = self.directory / "bundle.txt"
        nested = bundle / "nested.txt"
        nested.mkdir(parents=True)
        (bundle / "a.txt").write_bytes(b"123")
        (bundle / "alias.txt").symlink_to("a.txt")
        (bundle / "ignored.log").write_bytes(b"x" * 19)
        (bundle / "loop").symlink_to(bundle, target_is_directory=True)
        (nested / "b.txt").write_bytes(b"12345")
        (self.directory / "top.txt").write_bytes(b"12345")

        for recursive in (False, True):
            for view in ("-l", "-w"):
                with self.subTest(recursive=recursive, view=view):
                    flags = ["-t", view]
                    if recursive:
                        flags.append("-r")
                    result = self.run_c(*flags, self.directory, "*.txt")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    text = without_colors(result.stdout)
                    bundle_line = next(line for line in text.splitlines() if "bundle.txt" in line)
                    if view == "-l":
                        self.assertRegex(bundle_line, r"11 B\s+\(total\)")
                    else:
                        self.assertIn("[11 B]", bundle_line)
                    self.assertIn("[3 files]", bundle_line)
                    if recursive:
                        nested_line = next(line for line in text.splitlines() if "nested.txt" in line)
                        if view == "-l":
                            self.assertRegex(nested_line, r"5 B\s+\(total\)")
                        else:
                            self.assertIn("[5 B]", nested_line)
                        self.assertIn("[1 file]", nested_line)
                        self.assertIn("Total: Files: 4 (total) | Dirs: 2 | Size: 16 B (total)", text)
                    else:
                        self.assertIn("Total: Files: 4 (total) | Dirs: 1 | Size: 16 B (total)", text)
                    self.assertNotIn("ignored.log", text)

        result = self.run_c("-r", "-l", self.directory, "*.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("(total)", result.stdout)
        self.assertIn("Total: Files: 4 | Dirs: 2 | Size: 16 B", without_colors(result.stdout))

        result = self.run_c("-t", "-w", "-l", self.directory, "*.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        bundle_line = next(line for line in without_colors(result.stdout).splitlines()
                           if "bundle.txt" in line)
        self.assertRegex(bundle_line, r"11 B\s+\(total\)")

    def test_total_summary_searches_unmatched_subdirectories(self):
        matched = self.directory / "matched.txt"
        matched.mkdir()
        (matched / "inside.txt").write_bytes(b"123")
        nested = self.directory / "unmatched" / "deeper"
        nested.mkdir(parents=True)
        (nested / "hidden.txt").write_bytes(b"1234")
        (nested / "ignored.log").write_bytes(b"ignored")
        (self.directory / "without-matches").mkdir()
        (self.directory / "without-matches" / "ignored.log").write_bytes(b"ignored")
        (self.directory / "top.txt").write_bytes(b"12")
        (self.directory / "alias.txt").symlink_to("top.txt")
        (self.directory / "dir-link").symlink_to("unmatched", target_is_directory=True)

        for view in ("-l", "-w"):
            for recursive in (False, True):
                with self.subTest(view=view, recursive=recursive):
                    flags = ["-t", "-v", view]
                    if recursive:
                        flags.append("-r")
                    result = self.run_c(*flags, self.directory, "*.txt")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    text = without_colors(result.stdout)
                    expected_dirs = 3 if recursive else 2
                    self.assertIn(f"Total: Files: 4 (total) | Dirs: {expected_dirs} | Size: 11 B (total)", text)
                    matched_line = next(line for line in text.splitlines() if "matched.txt" in line)
                    self.assertIn("[1 file]", matched_line)
                    self.assertIn("3 B", matched_line)
                    unmatched_line = next(line for line in text.splitlines() if "unmatched" in line)
                    self.assertIn("[1 file]", unmatched_line)
                    self.assertIn("4 B", unmatched_line)
                    self.assertNotIn("without-matches", text)
                    self.assertNotIn("dir-link", text)
                    self.assertEqual("deeper" in text, recursive)
                    self.assertEqual("hidden.txt" in text, recursive)
                    self.assertNotIn("ignored.log", text)

    def test_total_shows_unmatched_directory_with_zero_byte_match(self):
        zero = self.directory / "zero"
        zero.mkdir()
        (zero / "empty.txt").touch()
        (self.directory / "empty-match.txt").mkdir()
        (self.directory / "no-matches").mkdir()

        for recursive in (False, True):
            with self.subTest(recursive=recursive):
                flags = ["-t", "-l"]
                if recursive:
                    flags.append("-r")
                result = self.run_c(*flags, self.directory, "*.txt")
                self.assertEqual(result.returncode, 0, result.stderr)
                text = without_colors(result.stdout)
                zero_line = next(line for line in text.splitlines() if line.startswith("📂 zero "))
                self.assertRegex(zero_line, r"0 B\s+\(total\) \[1 file\]")
                self.assertIn("empty-match.txt", text)
                self.assertNotIn("no-matches", text)
                self.assertIn("Total: Files: 1 (total) | Dirs: 2 | Size: 0 B (total)", text)

    def test_total_reports_errors_in_unmatched_subdirectories(self):
        unmatched = self.directory / "unmatched"
        unmatched.mkdir()
        (unmatched / "broken.txt").symlink_to("missing")
        (unmatched / "ignored-broken").symlink_to("missing")
        (unmatched / "found.txt").write_bytes(b"123")
        result = self.run_c("-t", "-l", self.directory, "*.txt")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("found.txt", result.stdout)
        self.assertIn("Files: 1 (total) | Dirs: 1 | Size: 3 B (total)",
                      without_colors(result.stdout))
        self.assertIn("unmatched", result.stdout)
        self.assertIn("(partial total)", result.stdout)
        self.assertIn("(1 error; consult journal)", result.stdout)

    def test_unmatched_files_produce_zero_directory_totals(self):
        bundle = self.directory / "bundle.txt"
        bundle.mkdir()
        (bundle / "ignored.log").write_bytes(b"123")
        for recursive in (False, True):
            with self.subTest(recursive=recursive):
                flags = ["-t", "-w"]
                if recursive:
                    flags.append("-r")
                result = self.run_c(*flags, self.directory, "*.txt")
                self.assertEqual(result.returncode, 0, result.stderr)
                text = without_colors(result.stdout)
                self.assertIn("bundle.txt [0 B] [0 files]", text)
                self.assertIn("Total: Files: 0 (total) | Dirs: 1 | Size: 0 B (total)", text)

    def test_summary_labels_total_files_without_double_counting(self):
        bundle = self.directory / "bundle.txt"
        nested = bundle / "nested"
        nested.mkdir(parents=True)
        (self.directory / "top.txt").write_bytes(b"x")
        for i in range(399):
            parent = bundle if i < 200 else nested
            (parent / f"file{i}.txt").touch()
        (nested / "ignored.log").write_bytes(b"ignored")

        normal = self.run_c("-l", self.directory, "*.txt")
        self.assertEqual(normal.returncode, 0, normal.stderr)
        self.assertIn("Total: Files: 1 | Dirs: 1 | Size: 1 B", without_colors(normal.stdout))
        for flags in (("-t", "-l"), ("-t", "-w"), ("-r", "-t", "-w")):
            with self.subTest(flags=flags):
                result = self.run_c(*flags, self.directory, "*.txt")
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = without_colors(result.stdout).splitlines()
                dirs = 2 if "-r" in flags else 1
                summary = f"Total: Files: 400 (total) | Dirs: {dirs} | Size: 1 B (total)"
                self.assertEqual(lines[-1], summary)
                self.assertEqual(lines[-2], "─" * len(summary))

    def test_automatic_wide_view_shows_requested_directory_totals(self):
        bundle = self.directory / "bundle"
        bundle.mkdir()
        (bundle / "item").write_bytes(b"123")
        for i in range(24):
            (self.directory / f"file{i}").touch()
        result = self.run_c("-t", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("bundle [3 B] [1 file]", without_colors(result.stdout))
        self.assertIn("Total: Files: 25 (total) | Dirs: 1 | Size: 3 B (total)",
                      without_colors(result.stdout))

    def test_wide_view_skips_nested_scans_without_totals(self):
        bundle = self.directory / "bundle"
        bundle.mkdir()
        (bundle / "broken").symlink_to("missing")
        normal = self.run_c("-w", self.directory)
        self.assertEqual(normal.returncode, 0, normal.stderr)
        self.assertNotIn("partial", normal.stdout)
        total = self.run_c("-t", "-w", self.directory)
        self.assertEqual(total.returncode, 1)
        self.assertIn("bundle [0 B, partial]", without_colors(total.stdout))
        self.assertIn("[0 files, partial]", without_colors(total.stdout))
        self.assertIn("Files: 0 (total) | Dirs: 1 | Size: 0 B (total)", without_colors(total.stdout))
        self.assertIn("(1 error; consult journal)", total.stdout)

    def test_total_summarizes_nested_and_direct_errors(self):
        for name in ("first", "second"):
            directory = self.directory / name
            directory.mkdir()
            (directory / "broken").symlink_to("missing")
        (self.directory / "direct-broken").symlink_to("missing")
        result = self.run_c("-t", "-l", self.directory)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertIn("(3 errors; consult journal)", result.stdout)
        self.assertEqual(without_colors(result.stdout).count("(partial total)"), 2)

    def test_recursive_totals_propagate_partial_errors_once(self):
        outer = self.directory / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True)
        (inner / "good").write_bytes(b"123")
        (inner / "broken").symlink_to("missing")
        for view in ("-l", "-w"):
            with self.subTest(view=view):
                result = self.run_c("-r", "-t", view, self.directory)
                self.assertEqual(result.returncode, 1)
                text = without_colors(result.stdout)
                self.assertIn("(1 error; consult journal)", text)
                self.assertIn("Files: 1 (total)", text)
                self.assertIn("Size: 3 B (total)", text)
                self.assertEqual(result.stderr, "")
                if view == "-l":
                    self.assertEqual(text.count("(partial total)"), 2)
                else:
                    self.assertEqual(text.count("[3 B, partial]"), 2)
                self.assertEqual(text.count("[1 file, partial]"), 2)

    def test_directory_file_counts_include_special_files_but_not_directory_links(self):
        bundle = self.directory / "bundle"
        bundle.mkdir()
        (bundle / "file").write_bytes(b"123")
        (bundle / "link").symlink_to("file")
        (bundle / "loop").symlink_to(bundle, target_is_directory=True)
        os.mkfifo(bundle / "pipe")
        for recursive in (False, True):
            with self.subTest(recursive=recursive):
                flags = ["-t", "-l"]
                if recursive:
                    flags.append("-r")
                result = self.run_c(*flags, self.directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                text = without_colors(result.stdout)
                bundle_line = next(line for line in text.splitlines() if "bundle" in line)
                self.assertRegex(bundle_line, r"6 B\s+\(total\) \[3 files\]")
                expected_dirs = 2 if recursive else 1
                self.assertIn(
                    f"Total: Files: 3 (total) | Dirs: {expected_dirs} | Size: 6 B (total)", text
                )

    @unittest.skipIf(os.geteuid() == 0, "root bypasses directory permissions")
    def test_permission_errors_keep_other_results_and_mark_partial(self):
        bundle = self.directory / "bundle"
        denied = bundle / "denied"
        allowed = bundle / "allowed"
        denied.mkdir(parents=True)
        allowed.mkdir()
        (allowed / "visible.txt").write_bytes(b"12345")
        denied.chmod(0)
        try:
            for flag in ("-t", "-r"):
                result = self.run_c(flag, "-l", self.directory)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, "")
                self.assertIn("5 B", result.stdout)
                self.assertIn("(1 error; consult journal)", result.stdout)
                self.assertIn("\033[1;31m", result.stdout)
                self.assertNotIn("Zero files or directories", result.stdout)
        finally:
            denied.chmod(0o700)

    def test_broken_symlink_is_reported_without_hiding_other_entries(self):
        (self.directory / "broken").symlink_to("missing")
        (self.directory / "also-broken").symlink_to("missing")
        (self.directory / "good.txt").write_text("123")
        result = self.run_c("-l", self.directory)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertIn("good.txt", result.stdout)
        self.assertIn("(2 errors; consult journal)", result.stdout)
        summary = "Total: Files: 1 | Dirs: 0 | Size: 3 B (2 errors; consult journal)"
        self.assertIn(f"\033[1;31m{'─' * len(summary)}\033[0m\n"
                      f"\033[0;37m{summary}\033[0m\n", result.stdout)

    def test_single_error_summary(self):
        (self.directory / "broken").symlink_to("missing")
        result = self.run_c("-l", self.directory)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        lines = without_colors(result.stdout).splitlines()
        self.assertEqual(lines[-1], "Total: Files: 0 | Dirs: 0 | Size: 0 B (1 error; consult journal)")
        self.assertEqual(lines[-2], "─" * len(lines[-1]))

    def test_total_summary_text_is_white_with_and_without_errors(self):
        (self.directory / "good.txt").write_text("123")
        for errors in (False, True):
            with self.subTest(errors=errors):
                if errors:
                    (self.directory / "broken").symlink_to("missing")
                result = self.run_c("-t", "-l", self.directory)
                self.assertEqual(result.returncode, int(errors), result.stderr)
                summary = "Total: Files: 1 (total) | Dirs: 0 | Size: 3 B (total)"
                if errors:
                    summary += " (1 error; consult journal)"
                color = "\033[1;31m" if errors else "\033[1;32m"
                self.assertIn(f"{color}{'─' * len(summary)}\033[0m\n"
                              f"\033[0;37m{summary}\033[0m\n", result.stdout)

    def test_filtered_search_ignores_unmatched_broken_links(self):
        nested = self.directory / "nested"
        nested.mkdir()
        (nested / "good.txt").write_bytes(b"123")
        (nested / "ignored-broken").symlink_to("missing")
        (self.directory / "ignored-broken").symlink_to("missing")
        for flags in (("-l",), ("-r", "-l"), ("-t", "-l"), ("-r", "-t", "-l")):
            with self.subTest(flags=flags):
                result = self.run_c(*flags, self.directory, "*.txt")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertNotIn("partial", result.stdout)
                self.assertNotIn("ignored-broken", result.stdout)
                if "-r" in flags or "-t" in flags:
                    self.assertIn("Files: 1", without_colors(result.stdout))

        (nested / "matching.txt").symlink_to("missing")
        for flags in (("-r", "-l"), ("-t", "-l"), ("-r", "-t", "-l")):
            with self.subTest(flags=flags):
                result = self.run_c(*flags, self.directory, "*.txt")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, "")
                self.assertIn("(1 error; consult journal)", result.stdout)
                self.assertNotIn("matching.txt", result.stdout)

    def test_invalid_target_is_summarized(self):
        target = self.directory / "missing"
        result = self.run_c("-l", target)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertIn("(1 error; consult journal)", result.stdout)

    def test_wide_names_preserve_utf8_and_emoji_clusters(self):
        for name in ("aaaaaaaaaaaa👩‍💻xyz", "zzzz", "😀.txt", "e\u0301.txt"):
            (self.directory / name).touch()
        result = self.run_c("-w", self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("aaaaaaaaaaaa👩‍💻x> ", without_colors(result.stdout))
        self.assertNotIn("aaaaaaaaaaaa👩‍💻xyz", result.stdout)
        self.assertIn("😀.txt", result.stdout)
        self.assertIn("e\u0301.txt", result.stdout)

        text = self.terminal_output(84, ["-w", self.directory])
        self.assertIn("aaaaaaaaaaaa👩‍💻xyz", text)
        self.assertNotIn(">", text)

        text = self.terminal_output(18, ["-w", self.directory])
        self.assertIn("aaaaaaaaaaaa👩‍💻>", text)
        self.assertNotIn("aaaaaaaaaaaa👩‍💻xyz", text)
        self.assertIn("😀.txt", text)
        self.assertIn("e\u0301.txt", text)

    def test_wide_names_expand_only_to_their_column_width(self):
        name = "aversysuperlongfilenamesldkfjlksdjflkjsdfklsdjflksdj.AppImage"
        (self.directory / name).touch()
        for short in ("aaa", "bbb", "ccc"):
            (self.directory / short).touch()

        for flags in (("-w",), ("-t", "-w")):
            with self.subTest(flags=flags):
                text = self.terminal_output(80, [*flags, self.directory])
                self.assertIn("🎁 " + name[:15] + "> 📄 aaa", text)
                self.assertNotIn(name, text)
                self.assertIn("aaa", text)
                self.assertIn("bbb", text)
                self.assertIn("ccc", text)

        text = self.terminal_output(64, ["-w", self.directory, "*.AppImage"])
        self.assertIn("🎁 " + name + "\n", text)
        self.assertNotIn(">", text)

        text = self.terminal_output(63, ["-w", self.directory, "*.AppImage"])
        self.assertIn("🎁 " + name[:59] + ">\n", text)
        self.assertNotIn(name, text)

        text = self.terminal_output(120, ["-w", self.directory])
        self.assertIn("🎁 " + name[:25] + "> 📄 aaa", text)
        self.assertEqual(text.splitlines()[0].index("aaa"), 31)

    def test_automatic_wide_view_keeps_long_names_in_their_columns(self):
        name = "aversysuperlongfilenamesldkfjlksdjflkjsdfklsdjflksdj.AppImage"
        (self.directory / name).touch()
        for i in range(24):
            (self.directory / f"file{i}").touch()
        for flags in ((), ("-t",)):
            with self.subTest(flags=flags):
                text = self.terminal_output(80, [*flags, self.directory])
                self.assertIn("🎁 " + name + " ", text)
                self.assertNotIn(">", text)
                self.assertIn("file23", text)

        text = self.terminal_output(40, [self.directory])
        self.assertIn("🎁 " + name[:15] + ">", text)
        self.assertNotIn(name, text)

    def test_default_prefers_wide_when_entries_fit(self):
        for name in ("alpha", "bravo", "charlie", "delta"):
            (self.directory / name).touch()
        text = self.terminal_output(80, [self.directory])
        first = text.splitlines()[0]
        self.assertIn("📄 alpha", first)
        self.assertIn("📄 bravo", first)
        self.assertIn("📄 charlie", first)
        self.assertIn("📄 delta", first)
        self.assertNotIn("-rw", text)

        text = self.terminal_output(80, ["-l", self.directory])
        self.assertEqual(len([line for line in text.splitlines() if "-rw" in line]), 4)

        text = self.terminal_output(18, [self.directory])
        self.assertIn("📄 alpha", text.splitlines()[0])
        self.assertIn("📄 bravo", text.splitlines()[1])
        self.assertIn("📄 charlie", text.splitlines()[2])
        self.assertIn("📄 delta", text.splitlines()[3])

    def test_default_uses_compact_columns_for_uneven_names_and_totals(self):
        long_name = "directory-" + "x" * 45
        directory = self.directory / long_name
        directory.mkdir()
        (directory / "file").write_bytes(b"123")
        (self.directory / "a").touch()
        (self.directory / "b").touch()
        text = self.terminal_output(80, ["-t", self.directory])
        first = text.splitlines()[0]
        self.assertIn("📂 " + long_name + " [3 B] [1 file] 📄 a", first)
        self.assertTrue(text.splitlines()[1].startswith("📄 b"))
        self.assertNotIn(">", text)

        text = self.terminal_output(80, ["-t", "-l", self.directory])
        self.assertIn("(total)", text)
        self.assertIn("[1 file]", text)

    def test_default_keeps_detailed_view_for_a_single_entry_or_unfittable_names(self):
        (self.directory / "only").touch()
        text = self.terminal_output(80, [self.directory])
        self.assertIn("-rw", text)

        (self.directory / ("b" * 75)).touch()
        text = self.terminal_output(80, [self.directory])
        self.assertEqual(len([line for line in text.splitlines() if "-rw" in line]), 2)
        self.assertNotIn(">", text)

    def test_wide_long_directory_names_keep_totals(self):
        name = "long-directory-" + "x" * 45
        directory = self.directory / name
        directory.mkdir()
        (directory / "file").write_bytes(b"123")
        suffix = " [3 B] [1 file]"
        for width in (80, 60):
            with self.subTest(width=width):
                text = self.terminal_output(width, ["-t", "-w", self.directory])
                if width == 80:
                    self.assertIn("📂 " + name + suffix, text)
                else:
                    available = width - 3 - len(suffix)
                    self.assertIn("📂 " + name[:available - 1] + ">" + suffix, text)
                    self.assertNotIn(name, text)

    def test_wide_totals_leave_available_column_space_for_filenames(self):
        directory_name = "d" * 60
        directory = self.directory / directory_name
        directory.mkdir()
        (directory / "file").write_bytes(b"123")
        file_name = "r" * 60
        (self.directory / file_name).touch()
        (self.directory / "short").touch()
        text = self.terminal_output(80, ["-t", "-w", self.directory])
        first, second = text.splitlines()[:2]
        suffix = " [3 B] [1 file]"
        self.assertIn("📂 " + directory_name[:20] + ">" + suffix + " ", first)
        self.assertIn("📄 " + file_name[:35] + ">", first)
        self.assertEqual(first.index("📄"), 39)
        self.assertTrue(second.startswith("📄 short"))

        (self.directory / "zzz").touch()
        text = self.terminal_output(120, ["-t", "-w", self.directory])
        first, second = text.splitlines()[:2]
        self.assertIn("📂 " + directory_name[:20] + ">" + suffix, first)
        self.assertIn("📄 " + file_name[:35] + ">", first)
        self.assertEqual(first.index("📄 short"), 78)
        self.assertTrue(second.startswith("📄 zzz"))

    def test_wide_short_columns_keep_their_spacing(self):
        for name in ("aaa", "bbb", "ccc", "ddd", "eee"):
            (self.directory / name).touch()
        text = self.terminal_output(80, ["-w", self.directory])
        first_line = text.splitlines()[0]
        self.assertEqual([first_line.index(name) for name in ("aaa", "bbb", "ccc", "ddd")],
                         [2, 21, 40, 59])
        self.assertTrue(text.splitlines()[1].startswith("📄 eee"))

    def test_pause_is_disabled_when_redirected(self):
        for i in range(30):
            (self.directory / str(i)).touch()
        normal = self.run_c("-l", self.directory)
        paused = self.run_c("-p", "-l", self.directory)
        self.assertEqual(paused.returncode, 0, paused.stderr)
        self.assertEqual(paused.stdout, normal.stdout)
        self.assertNotIn("--More--", paused.stdout)

    def test_pause_on_terminal_and_quit(self):
        for i in range(20):
            (self.directory / str(i)).touch()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 5, 80, 0, 0))
        process = subprocess.Popen(
            [str(self.binary), "-p", "-l", str(self.directory)],
            stdin=slave, stdout=slave, stderr=slave, env=self.env,
        )
        os.close(slave)
        try:
            data = b""
            while b"--More--" not in data:
                ready, _, _ = select.select([master], [], [], 5)
                self.assertTrue(ready, "pause prompt did not appear")
                data += os.read(master, 4096)
            os.write(master, b"\n")
            data = b""
            while b"--More--" not in data:
                ready, _, _ = select.select([master], [], [], 5)
                self.assertTrue(ready, "next pause prompt did not appear")
                data += os.read(master, 4096)
            os.write(master, b"q\n")
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_recursive_totals_can_be_paused_and_quit(self):
        nested = self.directory / "nested"
        nested.mkdir()
        (nested / "item").write_bytes(b"123")
        for i in range(20):
            (self.directory / str(i)).touch()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 5, 80, 0, 0))
        process = subprocess.Popen(
            [str(self.binary), "-p", "-r", "-t", "-l", str(self.directory)],
            stdin=slave, stdout=slave, stderr=slave, env=self.env,
        )
        os.close(slave)
        try:
            data = b""
            while b"--More--" not in data:
                ready, _, _ = select.select([master], [], [], 5)
                self.assertTrue(ready, "pause prompt did not appear")
                data += os.read(master, 4096)
            os.write(master, b"q\n")
            self.assertEqual(process.wait(timeout=5), 0)
            while select.select([master], [], [], 0)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                data += chunk
            self.assertNotIn("Total: Files:", without_colors(data.decode("utf-8")))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_quitting_paused_totals_reports_scan_errors(self):
        nested = self.directory / "nested"
        nested.mkdir()
        (nested / "broken").symlink_to("missing")
        for i in range(20):
            (self.directory / str(i)).touch()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 5, 80, 0, 0))
        process = subprocess.Popen(
            [str(self.binary), "-p", "-t", "-l", str(self.directory)],
            stdin=slave, stdout=slave, stderr=subprocess.PIPE, env=self.env,
        )
        os.close(slave)
        try:
            data = b""
            while b"--More--" not in data:
                ready, _, _ = select.select([master], [], [], 5)
                self.assertTrue(ready, "pause prompt did not appear")
                data += os.read(master, 4096)
            os.write(master, b"q\n")
            _, stderr = process.communicate(timeout=5)
            self.assertEqual(process.returncode, 1)
            self.assertEqual(stderr.count(b"\n"), 1)
            self.assertEqual(stderr, b"c: 1 error; consult journal\n")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_help_explains_journal(self):
        self.fake_curl("0.3\n")
        result = self.run_c("--help")
        self.assertEqual(result.returncode, 0)
        help_text = without_colors(result.stdout)
        for flag in ("--list", "--wide", "--recursive", "--total", "--pause", "--help",
                     "--skip-virtual"):
            self.assertIn(flag, help_text)
        self.assertIn('c -r "*.txt"', help_text)
        self.assertIn("(find .txt files)", help_text)
        self.assertIn("(browse with pauses)", help_text)
        self.assertIn("-t scans subfolders", help_text)
        self.assertIn("folder links aren't followed", help_text)
        self.assertIn("-p needs a terminal", help_text)
        self.assertIn("Red means partial results", help_text)
        self.assertIn("consult journal", help_text)
        self.assertIn("admin@kervels.net", help_text)
        self.assertIn("journalctl -t colordir", help_text)
        self.assertIn("Latest version: 0.3 (up to date)", help_text)
        self.assertTrue(all(len(line) <= 80 for line in help_text.splitlines()))

    def test_help_checks_and_compares_versions(self):
        for version, expected in (
            ("0.3\n", "up to date"),
            ("0.3.0", "up to date"),
            ("0.10", "update available"),
            ("0.3.1", "update available"),
            ("0.2", "installed version is newer"),
        ):
            with self.subTest(version=version):
                self.fake_curl(version)
                result = self.run_c("-h")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("v. beta 0.3", result.stdout)
                self.assertIn(f"Latest version: {version.strip()} ({expected})", result.stdout)
                header = "  DIRECTORY LISTING // v. beta 0.3"
                status = f"Latest version: {version.strip()} ({expected})"
                separator = "  |  " if len(header) + 5 + len(status) <= 80 else "\n  "
                self.assertIn(header + separator + status, without_colors(result.stdout))
                arguments = (self.directory / "curl-args").read_text().splitlines()
                self.assertIn("https://kervels.net/colordir/colordir_ver.txt", arguments)
                self.assertIn("--max-time", arguments)
                self.assertIn("3", arguments)

    def test_help_adapts_to_terminal_width(self):
        self.fake_curl("0.3\n")
        for width in (80, 40):
            with self.subTest(width=width):
                help_text = self.help_on_terminal(width)
                lines = help_text.splitlines()
                self.assertTrue(all(len(line) <= width for line in lines), help_text)
                for flag in ("--list", "--wide", "--recursive", "--total", "--pause", "--help",
                             "--skip-virtual"):
                    self.assertIn(flag, help_text)
                self.assertIn('c -r "*.txt"', help_text)
                self.assertIn("HotDIR", help_text)
                self.assertIn("admin@kervels.net", help_text)
                if width == 80:
                    self.assertLessEqual(len(lines), 23)
                    paired = [line for line in lines if "--wide" in line or "--total" in line
                              or "--help" in line]
                    self.assertEqual(len(paired), 3)
                    self.assertEqual(
                        len({line.index("-w,") if "--wide" in line else
                             line.index("-t,") if "--total" in line else line.index("-h,")
                             for line in paired}),
                        1,
                    )
                    self.assertEqual(
                        len({line.index("Columns") if "--wide" in line else
                             line.index("Dir sizes") if "--total" in line else
                             line.index("Help and updates") for line in paired}),
                        1,
                    )
                else:
                    self.assertGreater(len(lines), 24)
                    option_lines = [line for line in lines if line.lstrip().startswith("-")]
                    self.assertEqual(len(option_lines), 7)
                    self.assertTrue(all(line.count("--") == 1 for line in option_lines))

    def test_narrow_help_keeps_version_failure_readable(self):
        self.fake_curl("", exit_code=22)
        help_text = self.help_on_terminal(40)
        self.assertTrue(all(len(line) <= 40 for line in help_text.splitlines()))
        normalized = " ".join(help_text.split())
        self.assertIn("Version check unavailable", normalized)
        self.assertIn("curl is missing or the request failed.", normalized)
        self.assertIn("--help", normalized)

    def test_help_column_threshold(self):
        self.fake_curl("0.3\n")
        wide_lines = self.help_on_terminal(80).splitlines()
        paired = [line for line in wide_lines if "--wide" in line or "--total" in line
                  or "--help" in line]
        threshold = max(map(len, paired))
        for width, expected_columns in ((threshold - 1, 1), (threshold, 2)):
            with self.subTest(width=width):
                lines = self.help_on_terminal(width).splitlines()
                self.assertTrue(all(len(line) <= width for line in lines))
                option_lines = [line for line in lines if line.lstrip().startswith("-")]
                self.assertEqual(len(option_lines), 7 if expected_columns == 1 else 4)
                self.assertEqual(sum(line.count("--") for line in option_lines), 7)
                self.assertEqual(sum(line.count("--") == 2 for line in option_lines),
                                 0 if expected_columns == 1 else 3)

    def test_help_reports_unavailable_or_invalid_version(self):
        for response, code, message in (
            ("", 22, "request failed"),
            ("0.3\nother", 0, "Invalid version data"),
            ("0.3\033[31m", 0, "Invalid version data"),
            ("1" * 1025, 0, "Invalid version data"),
        ):
            with self.subTest(response=response[:20], code=code):
                self.fake_curl(response, code)
                result = self.run_c("--help")
                self.assertEqual(result.returncode, 0)
                self.assertIn(message, result.stdout)
                self.assertIn("DIRECTORY LISTING // v. beta 0.3  |  Version check unavailable",
                              without_colors(result.stdout))
                self.assertNotIn("Latest version:", result.stdout)
        (self.directory / "curl").unlink()
        result = self.run_c("-h")
        self.assertEqual(result.returncode, 0)
        self.assertIn("curl is missing or the request failed", result.stdout)

    def test_normal_listing_does_not_check_version(self):
        self.fake_curl("0.3")
        result = self.run_c("-l", self.directory)
        self.assertEqual(result.returncode, 0)
        self.assertFalse((self.directory / "curl-args").exists())


if __name__ == "__main__":
    unittest.main()
