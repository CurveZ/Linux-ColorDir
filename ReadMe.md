# ColorDir - A Colorful Directory Listing Tool for Linux

ColorDir is a Linux command-line tool that provides a colorful and emoji-enhanced directory listing, inspired by the classic HDIR tool for DOS. It categorizes files by type and displays them with appropriate colors and icons for better visual clarity.

## History:  
About 30 years ago, I discovered HotDIR (hdir.com), a simple tool that brought color to my directory listings in MS-DOS. I loved it then, and today, I set out to create a tribute to it: ColorDir. Not as a replacement for `ls` or its deeper functionalities, but as both a nostalgic homage and an aesthetically pleasing way to view files, wrapped in the colors of the past.

[💌 Contact me @ GitHub 💌](https://github.com/Curvez)

---

## Program Website

Visit the official project webpage for more details:  
👉 **[@keRveL's NET](https://kervels.net/colordir)** 👈

---

## Features

- **Color-coded file types**: Different colors for programming files, text files, videos, pictures, compressed files, executables, and more.
- **Emoji support**: Adds emojis to represent file types and directories.
- **Recursive listing**: Option to list files and directories recursively.
- **Human-readable sizes**: Displays file and directory sizes in a readable format (e.g., KB, MB, GB).
- **Multi-column view**: Automatically adjusts to terminal width for a compact display.
- **Customizable patterns**: Supports wildcard patterns (`*`, `?`) for filtering files.
- **Error handling**: Summarizes inaccessible entries and continues where possible.

Wide listings keep columns aligned and let longer names use the space available
in each column. A `>` marks a name that cannot fit in its column; use `-l` to
see full names in detailed listings. By default, multiple entries use columns
when their full names and requested directory totals fit across the terminal;
otherwise small lists stay detailed. If entries exceed the available screen
height, wide view is used even when names must be shortened. Use `-w` to force
columns or `-l` to force detailed output.

The root `/swap.img` is displayed as a regular file rather than an archive;
other `.img` files retain their usual categorization.

`c -h` checks the latest version at
`https://kervels.net/colordir/colordir_ver.txt` using `curl`. The check times
out after three seconds; help remains available if `curl` or the network is
unavailable. The file should contain a dotted numeric version, such as `0.3`.
Help adapts its columns to the terminal width and may span multiple screens
on smaller terminals.

With `-r`, patterns filter displayed entries, but all real subdirectories are
searched. With `-t`, directories containing matching files are also listed even
when their own names do not match the pattern. For filtered searches, a directory
heading appears only when that directory contains displayed entries. Matching
directories are still listed, even if they are empty. An empty directory listing shows a dark-gray
`Zero files or directories` message; a non-empty directory with no wildcard
matches does not. Directory symlinks are listed but not traversed or
included in directory totals. File symlinks are counted using their target's size.
With a wildcard filter, unmatched symlinks are not inspected for errors; their
targets are not searched.
Totals include regular-file sizes, not directory or special-file sizes.

Use `-v` or `--skip-virtual` to omit the standard `/proc`, `/sys`, and `/dev`
paths, for example `c / -r -v`. This applies to listings and directory totals;
selecting one of these paths directly (including through a symlink) is an error.
Only those paths are excluded, not other mounts or links to their files elsewhere.
Without this option, existing behavior is unchanged. Sizes are apparent file
sizes, not allocated disk usage, even when these paths are excluded.

`-t` displays matching-file counts and size totals for each real directory,
in both detailed and wide views. Counts include matching non-directory entries,
including file symlinks and special files; only regular files contribute to
size totals. Wildcard patterns filter both counts and sizes.

With `-t`, the summary marks both file count and size as `(total)`. Without
`-r`, these totals include matching entries in the selected directory and all
its real subdirectories, even those whose names do not match the pattern.
Subdirectory contents are displayed only with `-r`. Directory counts reflect
directories in the displayed listing. Each matching file entry is
counted once, rather than adding overlapping directory totals. Calculating
totals requires scanning the tree before the listing is displayed. Combining
`-r` and `-t` also holds the recursive listing in memory during the scan.

Errors are summarized rather than printed individually and sent to syslog with
the `colordir` tag. This includes errors encountered while calculating
subdirectory totals. If a paused listing is quit before its summary, a single
error count is printed on stderr instead. On systems that forward syslog to the
system journal, inspect details with `journalctl -t colordir`.
The summary text stays normal white. The separator is green when successful and
red when there are errors; an error count and `consult journal` indicate that
results may be incomplete and the command exits nonzero.
Invalid command-line usage is still reported directly. Journal availability
depends on the system's logging configuration.

The summary shows file count, directory count, and total size, for example:
`Total: Files: 42 | Dirs: 11 | Size: 2.961 MB`.

Use `-p` to pause between screens when both input and output are terminals.
Press Enter to continue or `q` followed by Enter to quit. Redirected output is
never paused.

---

## Installation

To install, run the following command:

```bash
sudo wget -O /bin/c https://github.com/CurveZ/Linux-ColorDir/releases/latest/download/c && sudo chmod a+rx /bin/c
```

## Download

[You can download the latest version of ColorDir from the releases page](https://github.com/CurveZ/Linux-ColorDir/releases/latest).

[Or use this direct link to the latest release binary](https://github.com/CurveZ/Linux-ColorDir/releases/latest/download/c)


---


## Tested Systems

- Developed and tested on **Ubuntu Server 24.04 LTS**.  
- Likely compatible with other Linux distributions.

---

## To-Do

### Long-Term Goals

- Windows version.
- macOS compatibility.
- WSL support or dedicated version.

---

## Contribute

Contributions are welcome! If you'd like to improve ColorDir, here’s how you can help:

1. **Report Issues**: Found a bug or have a feature request? Open an issue on the [GitHub Issues page](https://github.com/CurveZ/Linux-ColorDir/issues).
2. **Submit Pull Requests**: Fork the repository, make your changes, and submit a pull request. Please ensure your code follows the existing style and includes relevant comments.
3. **Test and Provide Feedback**: Test ColorDir on different Linux distributions or environments and share your feedback.
4. **Spread the Word**: Share ColorDir with others who might find it useful!
### Development Setup

To set up the project locally:
```bash
# Clone the repository
git clone https://github.com/CurveZ/Linux-ColorDir.git
g++ -o c c.cpp --static
```

Run the regression tests with:

```bash
python3 -m unittest discover -s tests
```

