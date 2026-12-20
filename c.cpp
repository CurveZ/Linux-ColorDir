//
// Author: CurveZero
// Version: 0.3 (Beta)
// Date: May 2025
// Description: 
//   This program provides a colorful and emoji-enhanced directory listing tool for Linux.
//   It categorizes files by type, displays them with appropriate colors and icons, 
//   and supports features like recursive listing, pattern matching, and multi-column display.
//
// Features:
//   - Color-coded file types (e.g., programming files, text files, videos, pictures, etc.)
//   - Emoji support for file types and directories
//   - Recursive directory listing
//   - Human-readable file sizes
//   - Multi-column or detailed list view
//   - Pattern matching with wildcards (*, ?)
//
// Usage:
//   c [flags] [directory] [pattern]
//   Flags:
//     -r, --recursive   Recursive listing
//     -t, --total       Display total size of directories
//     -l, --list        Force detailed list view
//     -w, --wide        Force multi-column view
//     -p, --pause       Pause after each screen of output
//     -v, --skip-virtual  Skip /proc, /sys and /dev
//     -h, --help        Display help information

#include "hdir.h"
#include <cerrno>
#include <clocale>
#include <cstdio>
#include <cwchar>
#include <limits>
#include <optional>
#include <sstream>
#include <sys/wait.h>
#include <syslog.h>
#include <unordered_map>
#include <unordered_set>

std::string getPermissions(fs::file_status status) {
    const auto perms = status.permissions();
    std::string permissions;
    permissions += fs::is_directory(status) ? 'd' : '-';
    for (auto bit : {fs::perms::owner_read, fs::perms::owner_write, fs::perms::owner_exec,
                     fs::perms::group_read, fs::perms::group_write, fs::perms::group_exec,
                     fs::perms::others_read, fs::perms::others_write, fs::perms::others_exec}) {
        static constexpr char labels[] = "rwx";
        permissions += (perms & bit) != fs::perms::none ? labels[(permissions.size() - 1) % 3] : '-';
    }
    return permissions;
}

struct ErrorReporter {
    std::size_t count = 0;

    void report(const std::string& operation, const fs::path& path, const std::error_code& error) {
        ++count;
        const std::string message = operation + " '" + path.string() + "': " + error.message();
        syslog(LOG_ERR, "%s", message.c_str());
    }
};

// Categorize a file based on its extension or attributes
FileType categorizeFile(const fs::path& path, fs::file_status status, ErrorReporter& errors) {
    // Define common programming file extensions
    static const std::unordered_set<std::string> programmingExtensions = {
        ".cpp", ".h", ".py", ".java", ".cs", ".js", ".php", ".hs", ".rs", ".clj", ".sh", ".pl", ".lua",
        ".erl", ".ex", ".exs", ".scala", ".d", ".go", ".nim", ".lisp", ".cl", ".f90", ".f95", ".vhdl", ".verilog", 
        ".coffee", ".racket", ".dart", ".tcl", ".hlsl"
    };

    // Define common text file extensions
    static const std::unordered_set<std::string> textExtensions = {
        ".txt", ".md", ".rtf", ".log", ".ini", ".conf", ".config", ".nfo", ".readme", 
        ".html", ".htm", ".bak", ".asc", ".diff", ".lst", ".srt", ".mdown", ".text", 
        ".out", ".memo", ".patch", ".logfile", ".po", ".dat", ".env", ".sh", ".doc"
    };

    // Define common and less common video file extensions
    static const std::unordered_set<std::string> videoExtensions = {
        // Common video formats
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", 
        ".flv", ".webm", ".mpeg", ".mpg", ".m4v", 
        ".3gp", ".ogv", ".vob", ".ts", ".m2ts", 
        // Less common but explicitly video-related formats
        ".divx", ".rm", ".rmvb", ".asf", ".swf", 
        ".mxf", ".hevc", ".avchd", ".mts", ".ogm", 
        ".amv", ".drc", ".yuv", ".h264", ".h265"
    };

    // Define common picture file extensions
    static const std::unordered_set<std::string> pictureExtensions = {
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp", 
        ".svg", ".ico", ".raw", ".xpm", ".ppm", ".pgm", ".pbm", ".heic", ".heif"
    };

    // Define common compressed file extensions
    static const std::unordered_set<std::string> compressedExtensions = {
        ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar", ".zst", ".lz4", 
        ".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".tbz2", ".txz", ".tar.zst", 
        ".tzst", ".tar.lz4", ".tlz4", ".jar", ".war", ".ear", ".cab", ".deb", 
        ".rpm", ".apk", ".dmg", ".iso", ".img", ".appimage"
    };

    // Get file extension and convert to lowercase
    std::string extension = path.extension().string();
    std::transform(extension.begin(), extension.end(), extension.begin(),
                   [](unsigned char ch) { return std::tolower(ch); });

    if (fs::is_regular_file(status)) {
        if (path.filename() == "swap.img") {
            std::error_code ec;
            const bool inRoot = fs::equivalent(path.parent_path(), "/", ec);
            if (ec) errors.report("Cannot identify parent directory of", path, ec);
            else if (inRoot) return FileType::Other;
        }
        if (programmingExtensions.count(extension)) return FileType::Programming;
        if (textExtensions.count(extension)) return FileType::Text;
        if (videoExtensions.count(extension)) return FileType::Video;
        if (pictureExtensions.count(extension)) return FileType::Picture;
        if (compressedExtensions.count(extension)) return FileType::Compressed;
        
        // Check if the file is executable
        auto perms = status.permissions();
        if ((perms & fs::perms::owner_exec) != fs::perms::none) {
            return FileType::Executable;
        }
    }

    return FileType::Other;
}

// Get the appropriate color for a file type or directory
std::string getColor(FileType type, bool isDirectory = false) {
    if (isDirectory) return "\033[1;34m"; // Blue for directories

    switch (type) {
        case FileType::Programming: return "\033[0;36m";  // Cyan
        case FileType::Text: return "\033[0;32m";         // Green
        case FileType::Video: return "\033[0;35m";        // Magenta
        case FileType::Picture: return "\033[0;33m";      // Yellow
        case FileType::Compressed: return "\033[1;31m";   // Red
        case FileType::Hidden: return "\033[1;30m";       // Dark Gray
        case FileType::Executable: return "\033[1;36m";   // Bright Cyan
        default: return "\033[0m";                        // Default (white)
    }
}

// Convert a filesystem time to a time_t object
time_t to_time_t(const fs::file_time_type& ftime) {
    auto systemTime = std::chrono::time_point_cast<std::chrono::system_clock::duration>(
        ftime - fs::file_time_type::clock::now() + std::chrono::system_clock::now());
    return std::chrono::system_clock::to_time_t(systemTime);
}

struct Cluster {
    std::string bytes;
    int width;
};

// Keep combining marks, emoji modifiers, flags and ZWJ sequences with their base.
std::vector<Cluster> displayClusters(const std::string& text) {
    std::vector<Cluster> clusters;
    std::mbstate_t state{};
    bool joined = false;
    bool regional = false;
    for (size_t pos = 0; pos < text.size();) {
        wchar_t ch;
        size_t length = std::mbrtowc(&ch, text.data() + pos, text.size() - pos, &state);
        if (length == static_cast<size_t>(-1) || length == static_cast<size_t>(-2) || length == 0) {
            state = {};
            length = 1;
            ch = static_cast<unsigned char>(text[pos]);
        }
        int width = std::max(0, ::wcwidth(ch));
        const bool isRegional = ch >= 0x1f1e6 && ch <= 0x1f1ff;
        const bool modifier = (ch >= 0x1f3fb && ch <= 0x1f3ff) || ch == 0x20e3;
        const bool attach = !clusters.empty() &&
            (width == 0 || modifier || joined || (isRegional && regional));
        if (attach) {
            clusters.back().bytes.append(text, pos, length);
            if (joined || isRegional) clusters.back().width = std::max(clusters.back().width, width);
            if (ch == 0xfe0f || ch == 0x20e3 || modifier || isRegional)
                clusters.back().width = std::max(clusters.back().width, 2);
        } else {
            clusters.push_back({text.substr(pos, length), width});
        }
        joined = ch == 0x200d;
        regional = isRegional && !regional;
        pos += length;
    }
    return clusters;
}

int displayWidth(const std::string& text) {
    std::string visible;
    for (size_t i = 0; i < text.size(); ++i) {
        if (text[i] == '\033' && i + 1 < text.size() && text[i + 1] == '[') {
            i += 2;
            while (i < text.size() && (text[i] < '@' || text[i] > '~')) ++i;
        } else {
            visible += text[i];
        }
    }
    int width = 0;
    for (const auto& cluster : displayClusters(visible)) width += cluster.width;
    return width;
}

std::string truncateName(const std::string& name, int maxWidth) {
    if (maxWidth <= 0) return "";
    if (displayWidth(name) <= maxWidth) return name;
    std::string result;
    int width = 0;
    for (const auto& cluster : displayClusters(name)) {
        if (width + cluster.width > maxWidth - 1) break;
        result += cluster.bytes;
        width += cluster.width;
    }
    return result + ">";
}

struct TerminalSize {
    int width;
    int height;
};

TerminalSize terminalSize() {
    struct winsize w{};
    if (ioctl(STDOUT_FILENO, TIOCGWINSZ, &w) != 0) return {80, 24};
    return {w.ws_col ? w.ws_col : 80, w.ws_row ? w.ws_row : 24};
}

class Output {
    bool pause;
    int lines = 0;

public:
    bool quit = false;
    explicit Output(bool requested) : pause(requested && isatty(STDIN_FILENO) && isatty(STDOUT_FILENO)) {}

    void line(const std::string& text, int visibleWidth = -1) {
        if (quit) return;
        auto size = terminalSize();
        if (pause && lines >= std::max(1, size.height - 1)) {
            std::cout << "--More-- (Enter: continue, q: quit) " << std::flush;
            std::string answer;
            if (!std::getline(std::cin, answer) || (!answer.empty() && (answer[0] == 'q' || answer[0] == 'Q')))
                quit = true;
            std::cout << "\r\033[K" << std::flush;
            lines = 0;
            if (quit) return;
            size = terminalSize();
        }
        std::cout << text << '\n';
        const int width = visibleWidth >= 0 ? visibleWidth : displayWidth(text);
        lines += std::max(1, (width + size.width - 1) / size.width);
    }
};

struct Entry {
    fs::path path;
    fs::file_status status;
    FileType type;
    std::optional<std::uintmax_t> size;
    std::optional<fs::file_time_type> modified;
    std::optional<std::uintmax_t> fileCount;
    bool incomplete = false;
};

std::string toLower(std::string str) {
    std::transform(str.begin(), str.end(), str.begin(),
                   [](unsigned char ch) { return std::tolower(ch); });
    return str;
}

std::string icon(const Entry& entry) {
    if (fs::is_directory(entry.status)) return "📂 ";
    switch (entry.type) {
        case FileType::Programming: return "💻 ";
        case FileType::Text: return "📜 ";
        case FileType::Video: return "🎬 ";
        case FileType::Picture: return "🖼️ ";
        case FileType::Executable: return "⚙️ ";
        case FileType::Compressed: return "🎁 ";
        default: return "📄 ";
    }
}

std::string entryColor(const Entry& entry) {
    const auto name = entry.path.filename().string();
    return !name.empty() && name.front() == '.' ? "\033[1;30m" :
        getColor(entry.type, fs::is_directory(entry.status));
}

bool addSize(std::uintmax_t& total, std::uintmax_t size, const fs::path& path, ErrorReporter& errors) {
    if (size > std::numeric_limits<std::uintmax_t>::max() - total) {
        errors.report("Size total overflow for", path, std::make_error_code(std::errc::value_too_large));
        return false;
    }
    total += size;
    return true;
}

bool addFileCount(std::uintmax_t& total, std::uintmax_t count, const fs::path& path, ErrorReporter& errors) {
    if (count > std::numeric_limits<std::uintmax_t>::max() - total) {
        errors.report("File count overflow for", path, std::make_error_code(std::errc::value_too_large));
        return false;
    }
    total += count;
    return true;
}

std::string formatFileCount(std::uintmax_t count) {
    return std::to_string(count) + (count == 1 ? " file" : " files");
}

bool isVirtualRootEntry(const fs::path& name) {
    return name == "proc" || name == "sys" || name == "dev";
}

bool isVirtualPath(const fs::path& path) {
    auto part = path.begin();
    if (part == path.end() || *part != "/") return false;
    ++part;
    return part != path.end() && isVirtualRootEntry(*part);
}

struct DirectoryTotal {
    std::uintmax_t size = 0;
    std::uintmax_t files = 0;
    bool incomplete = false;
};

DirectoryTotal calculateDirectoryTotal(const fs::path& path, const std::string& pattern,
                                       ErrorReporter& errors) {
    DirectoryTotal total;
    std::vector<fs::path> pending{path};
    while (!pending.empty()) {
        const auto directory = pending.back();
        pending.pop_back();
        std::error_code ec;
        fs::directory_iterator it(directory, ec), end;
        if (ec) {
            errors.report("Cannot read directory", directory, ec);
            total.incomplete = true;
            continue;
        }
        while (it != end) {
            const auto entry = *it;
            struct stat metadata{};
            if (::lstat(entry.path().c_str(), &metadata) != 0) {
                errors.report("Cannot inspect", entry.path(), std::error_code(errno, std::generic_category()));
                total.incomplete = true;
            } else {
                const bool symlink = S_ISLNK(metadata.st_mode);
                const bool matches = fnmatch(pattern.c_str(), entry.path().filename().c_str(), FNM_PATHNAME) == 0;
                if (symlink && matches && ::stat(entry.path().c_str(), &metadata) != 0) {
                    errors.report("Cannot inspect", entry.path(), std::error_code(errno, std::generic_category()));
                    total.incomplete = true;
                } else if (S_ISDIR(metadata.st_mode) && !symlink) {
                    pending.push_back(entry.path());
                } else if (!S_ISDIR(metadata.st_mode) && matches) {
                    if (!addFileCount(total.files, 1, entry.path(), errors)) total.incomplete = true;
                    if (S_ISREG(metadata.st_mode) &&
                        !addSize(total.size, static_cast<std::uintmax_t>(metadata.st_size), entry.path(), errors))
                        total.incomplete = true;
                }
            }
            it.increment(ec);
            if (ec) {
                errors.report("Cannot continue reading directory", directory, ec);
                total.incomplete = true;
            }
        }
    }
    return total;
}

void printEntry(const Entry& entry, bool showTotalSize, Output& output) {
    const bool directory = fs::is_directory(entry.status);
    const std::string name = entry.path.filename().string();
    const std::string symbol = icon(entry);
    std::ostringstream line;
    line << symbol << entryColor(entry) << name
         << std::string(std::max(0, 20 - displayWidth(name)), ' ')
         << " " << getPermissions(entry.status);
    if (entry.size && (!directory || showTotalSize)) {
        line << " " << std::setw(10) << std::left << formatSize(*entry.size);
        if (directory) {
            line << (entry.incomplete ? " (partial total)" : " (total)");
            if (entry.fileCount)
                line << " [" << formatFileCount(*entry.fileCount)
                     << (entry.incomplete ? ", partial]" : "]");
        }
    } else if (fs::is_regular_file(entry.status)) {
        line << " " << std::setw(10) << std::left << "?";
    }
    if (entry.modified) {
        auto time = to_time_t(*entry.modified);
        if (auto* local = std::localtime(&time)) line << " " << std::put_time(local, "%Y-%m-%d %H:%M:%S");
    }
    line << "\033[0m";
    // ANSI color sequences do not occupy terminal cells.
    output.line(line.str());
}

std::string wideSizeSuffix(const Entry& entry, bool showTotalSize) {
    if (!showTotalSize || !fs::is_directory(entry.status) || !entry.size) return {};
    std::string suffix = " [" + formatSize(*entry.size) + (entry.incomplete ? ", partial]" : "]");
    if (entry.fileCount)
        suffix += " [" + formatFileCount(*entry.fileCount) + (entry.incomplete ? ", partial]" : "]");
    return suffix;
}

int wideEntryWidth(const Entry& entry, bool showTotalSize) {
    return displayWidth(icon(entry)) + displayWidth(entry.path.filename().string()) +
        displayWidth(wideSizeSuffix(entry, showTotalSize));
}

std::vector<int> automaticWideColumns(const std::vector<Entry>& entries, bool showTotalSize, int terminalWidth) {
    if (entries.size() < 2) return {};
    int suffixWidth = 0;
    for (const auto& entry : entries)
        suffixWidth = std::max(suffixWidth, displayWidth(wideSizeSuffix(entry, showTotalSize)));
    const int minimumColumnWidth = 19 + suffixWidth;
    const int maximumColumns = std::min(static_cast<int>(entries.size()), terminalWidth / minimumColumnWidth);
    for (int columns = maximumColumns; columns >= 2; --columns) {
        const int columnWidth = terminalWidth / columns;
        bool fits = true;
        for (const auto& entry : entries) {
            if (wideEntryWidth(entry, showTotalSize) > columnWidth - 1) {
                fits = false;
                break;
            }
        }
        // Widths exclude the separating space that displayMultiColumn adds.
        if (fits) return std::vector<int>(columns, columnWidth - 1);
    }

    const int maximumCompactColumns = std::min(static_cast<int>(entries.size()), terminalWidth / 4);
    for (int columns = maximumCompactColumns; columns >= 2; --columns) {
        std::vector<int> widths(columns, 0);
        int totalWidth = columns - 1;
        for (size_t i = 0; i < entries.size(); ++i) {
            const int column = static_cast<int>(i % columns);
            widths[column] = std::max(widths[column], wideEntryWidth(entries[i], showTotalSize));
        }
        for (int width : widths) totalWidth += width;
        if (totalWidth <= terminalWidth) return widths;
    }
    return {};
}

void displayMultiColumn(const std::vector<Entry>& entries, bool showTotalSize, Output& output,
                        const std::vector<int>& automaticColumns = {}) {
    int suffixWidth = 0;
    if (showTotalSize) {
        for (const auto& entry : entries)
            suffixWidth = std::max(suffixWidth, displayWidth(wideSizeSuffix(entry, showTotalSize)));
    }
    const int minimumColumnWidth = 19 + suffixWidth;
    const int terminalWidth = terminalSize().width;
    const int columns = automaticColumns.empty() ? std::min(static_cast<int>(entries.size()),
        std::max(1, terminalWidth / minimumColumnWidth)) : static_cast<int>(automaticColumns.size());
    if (columns == 0) return;
    const int columnWidth = terminalWidth / columns;
    for (size_t start = 0; start < entries.size() && !output.quit; start += columns) {
        std::ostringstream line;
        int rowWidth = 0;
        for (size_t i = start; i < entries.size() && i < start + static_cast<size_t>(columns); ++i) {
            const int column = static_cast<int>(i - start);
            const int widthAvailable = automaticColumns.empty() ? columnWidth : automaticColumns[column];
            const auto& entry = entries[i];
            const auto symbol = icon(entry);
            const auto suffix = wideSizeSuffix(entry, showTotalSize);
            const int nameWidth = std::max(1, widthAvailable - displayWidth(symbol) - displayWidth(suffix) -
                (automaticColumns.empty() && columns > 1 ? 1 : 0));
            const auto name = truncateName(entry.path.filename().string(), nameWidth);
            const int width = displayWidth(symbol) + displayWidth(name) + displayWidth(suffix);
            line << entryColor(entry) << symbol << name << suffix << "\033[0m";
            if (i + 1 < entries.size() && i + 1 < start + static_cast<size_t>(columns)) {
                const int padding = std::max(0, widthAvailable - width) + (automaticColumns.empty() ? 0 : 1);
                line << std::string(padding, ' ');
                rowWidth += widthAvailable + (automaticColumns.empty() ? 0 : 1);
            } else {
                rowWidth += width;
            }
        }
        output.line(line.str(), rowWidth);
    }
}

struct DirectoryContents {
    std::vector<Entry> entries;
    std::vector<fs::path> subdirectories;
    std::uintmax_t directSize = 0;
    std::uintmax_t directFiles = 0;
    bool incomplete = false;
    bool readable = true;
    bool empty = true;
};

DirectoryContents readDirectoryContents(const fs::path& path, const std::string& pattern,
    bool recursive, bool showTotalSize, bool skipVirtualEntries,
    std::uintmax_t& totalFiles, int& totalDirs, std::uintmax_t& totalSizeShown,
    ErrorReporter& errors) {
    DirectoryContents result;
    const auto previousErrors = errors.count;
    std::vector<Entry> directories, files;
    std::error_code ec;
    fs::directory_iterator it(path, ec), end;
    if (ec) {
        errors.report("Cannot read directory", path, ec);
        result.incomplete = true;
        result.readable = false;
        return result;
    }
    while (it != end) {
        result.empty = false;
        const auto item = *it;
        if (skipVirtualEntries && isVirtualRootEntry(item.path().filename())) {
            it.increment(ec);
            if (ec) errors.report("Cannot continue reading directory", path, ec);
            continue;
        }
        const auto linkStatus = item.symlink_status(ec);
        if (ec) {
            errors.report("Cannot inspect", item.path(), ec);
        } else {
            const bool symlink = fs::is_symlink(linkStatus);
            const bool matches = fnmatch(pattern.c_str(), item.path().filename().c_str(), FNM_PATHNAME) == 0;
            auto status = symlink && matches ? item.status(ec) : linkStatus;
            if (ec) {
                errors.report("Cannot inspect", item.path(), ec);
            } else {
                const bool directory = fs::is_directory(status);
                if (directory && !symlink && recursive) result.subdirectories.push_back(item.path());
                std::optional<DirectoryTotal> directoryTotal;
                if (directory && !symlink && showTotalSize && !recursive) {
                    ErrorReporter scanErrors;
                    directoryTotal = calculateDirectoryTotal(item.path(), pattern, scanErrors);
                    errors.count += scanErrors.count;
                    addFileCount(totalFiles, directoryTotal->files, item.path(), errors);
                    addSize(totalSizeShown, directoryTotal->size, item.path(), errors);
                }
                const bool containsMatches = directoryTotal && directoryTotal->files > 0;
                const bool pendingTotal = directory && !symlink && recursive && showTotalSize;
                if (matches || containsMatches || pendingTotal) {
                    Entry entry{item.path(), status, categorizeFile(item.path(), status, errors), {}, {}, {}};
                    if (directory) {
                        ++totalDirs;
                        if (directoryTotal) {
                            entry.size = directoryTotal->size;
                            entry.fileCount = directoryTotal->files;
                            entry.incomplete = directoryTotal->incomplete;
                        }
                        directories.push_back(std::move(entry));
                    } else {
                        addFileCount(totalFiles, 1, item.path(), errors);
                        if (recursive && showTotalSize)
                            addFileCount(result.directFiles, 1, item.path(), errors);
                        if (fs::is_regular_file(status)) {
                            auto size = item.file_size(ec);
                            if (ec) errors.report("Cannot get size of", item.path(), ec);
                            else {
                                entry.size = size;
                                addSize(totalSizeShown, size, item.path(), errors);
                                if (recursive && showTotalSize)
                                    addSize(result.directSize, size, item.path(), errors);
                            }
                        }
                        auto modified = item.last_write_time(ec);
                        if (ec) errors.report("Cannot get modification time of", item.path(), ec);
                        else entry.modified = modified;
                        files.push_back(std::move(entry));
                    }
                }
            }
        }
        it.increment(ec);
        if (ec) errors.report("Cannot continue reading directory", path, ec);
    }
    auto byName = [](const auto& a, const auto& b) {
        return toLower(a.path.filename().string()) < toLower(b.path.filename().string());
    };
    std::sort(directories.begin(), directories.end(), byName);
    std::sort(files.begin(), files.end(), [&](const Entry& a, const Entry& b) {
        return a.type != b.type ? a.type < b.type : byName(a, b);
    });
    std::sort(result.subdirectories.begin(), result.subdirectories.end(), [](const auto& a, const auto& b) {
        return toLower(a.filename().string()) < toLower(b.filename().string());
    });
    directories.insert(directories.end(), files.begin(), files.end());
    result.entries = std::move(directories);
    result.incomplete = errors.count != previousErrors;
    return result;
}

void displayDirectoryEntries(const DirectoryContents& contents, bool showEmpty, bool showTotalSize,
                             bool forceList, bool forceWide, Output& output) {
    if (contents.empty && showEmpty) {
        output.line("\033[1;30mZero files or directories\033[0m");
        return;
    }
    const auto& entries = contents.entries;
    if (!forceList) {
        if (forceWide) {
            displayMultiColumn(entries, showTotalSize, output);
            return;
        }
        const auto size = terminalSize();
        const auto columns = automaticWideColumns(entries, showTotalSize, size.width);
        if (!columns.empty()) {
            displayMultiColumn(entries, showTotalSize, output, columns);
            return;
        }
        if (entries.size() > static_cast<size_t>(std::max(0, size.height - 3))) {
            displayMultiColumn(entries, showTotalSize, output);
            return;
        }
    }
    for (const auto& entry : entries) {
        if (output.quit) break;
        printEntry(entry, showTotalSize, output);
    }
}

void listDirectoryContents(const fs::path& path, const std::string& pattern,
    bool recursive, bool showTotalSize, bool forceList, bool forceWide, bool skipVirtualEntries,
    std::uintmax_t& totalFiles, int& totalDirs, std::uintmax_t& totalSizeShown,
    ErrorReporter& errors, Output& output, bool showHeading = false) {

    if (showHeading && pattern == "*") {
        output.line("");
        output.line(path.string() + ":");
        if (output.quit) return;
    }
    auto contents = readDirectoryContents(path, pattern, recursive, showTotalSize, skipVirtualEntries,
                                          totalFiles, totalDirs, totalSizeShown, errors);
    if (!contents.readable) return;
    if (showHeading && pattern != "*" && !contents.entries.empty()) {
        output.line("");
        output.line(path.string() + ":");
    }
    displayDirectoryEntries(contents, !showHeading || pattern == "*", showTotalSize,
                            forceList, forceWide, output);
    for (const auto& dir : contents.subdirectories) {
        if (output.quit) break;
        listDirectoryContents(dir, pattern, recursive, showTotalSize, forceList, forceWide, false,
                              totalFiles, totalDirs, totalSizeShown, errors, output, true);
    }
}

struct RecursiveDirectory {
    fs::path path;
    DirectoryContents contents;
    std::vector<RecursiveDirectory> children;
    std::uintmax_t size = 0;
    std::uintmax_t files = 0;
    bool incomplete = false;
};

RecursiveDirectory scanRecursiveTotals(const fs::path& path, const std::string& pattern,
    bool skipVirtualEntries, std::uintmax_t& totalFiles, int& totalDirs,
    std::uintmax_t& totalSizeShown, ErrorReporter& errors) {
    RecursiveDirectory result;
    result.path = path;
    result.contents = readDirectoryContents(path, pattern, true, true, skipVirtualEntries,
                                           totalFiles, totalDirs, totalSizeShown, errors);
    result.size = result.contents.directSize;
    result.files = result.contents.directFiles;
    result.incomplete = result.contents.incomplete;

    std::unordered_map<fs::path, size_t> directoryEntries;
    for (size_t i = 0; i < result.contents.entries.size(); ++i) {
        if (fs::is_directory(result.contents.entries[i].status))
            directoryEntries.emplace(result.contents.entries[i].path, i);
    }
    const auto subdirectories = std::move(result.contents.subdirectories);
    result.children.reserve(subdirectories.size());
    for (const auto& dir : subdirectories) {
        auto child = scanRecursiveTotals(dir, pattern, false, totalFiles, totalDirs, totalSizeShown, errors);
        const auto entry = directoryEntries.find(dir);
        if (entry != directoryEntries.end()) {
            result.contents.entries[entry->second].size = child.size;
            result.contents.entries[entry->second].fileCount = child.files;
            result.contents.entries[entry->second].incomplete = child.incomplete;
        }
        if (!addSize(result.size, child.size, dir, errors)) result.incomplete = true;
        if (!addFileCount(result.files, child.files, dir, errors)) result.incomplete = true;
        result.incomplete = result.incomplete || child.incomplete;
        result.children.push_back(std::move(child));
    }
    auto& entries = result.contents.entries;
    entries.erase(std::remove_if(entries.begin(), entries.end(), [&](const Entry& entry) {
        const bool remove = fs::is_directory(entry.status) && entry.fileCount && *entry.fileCount == 0 &&
            fnmatch(pattern.c_str(), entry.path.filename().c_str(), FNM_PATHNAME) != 0;
        if (remove) --totalDirs;
        return remove;
    }), entries.end());
    return result;
}

void displayRecursiveTotals(const RecursiveDirectory& directory, const std::string& pattern,
    bool forceList, bool forceWide, Output& output, bool showHeading = false) {
    if (showHeading && (pattern == "*" || !directory.contents.entries.empty())) {
        output.line("");
        output.line(directory.path.string() + ":");
    }
    if (output.quit || !directory.contents.readable) return;
    displayDirectoryEntries(directory.contents, !showHeading || pattern == "*", true,
                            forceList, forceWide, output);
    for (const auto& child : directory.children) {
        if (output.quit) break;
        displayRecursiveTotals(child, pattern, forceList, forceWide, output, true);
    }
}

// Display an error message and usage instructions
void showError(const std::string& errorMessage) {
    const std::string red = "\033[31m";  // ANSI escape code for red text
    const std::string reset = "\033[0m"; // Reset to default color
    std::cerr << red << "Error: " << reset << errorMessage << ". Try: c -h" << std::endl;
    syslog(LOG_ERR, "%s", errorMessage.c_str());
    std::exit(1); // Exit with error code
}

// Parse command-line arguments and handle errors
void parseTargets(int argc, char* argv[], std::string& dir, std::string& pattern, std::vector<std::string>& flags) {
    dir = ".";      // Default directory
    pattern = "*";  // Default pattern (match everything)

    if (argc == 1) {
        // If no arguments are provided, assume default behavior (like 'ls')
        return;
    }

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];

        if (arg.empty()) {
            showError("Empty argument");
        } else if (arg[0] == '-') {
            // Handle flags
            if (arg == "-r" || arg == "--recursive") flags.push_back(arg);
            else if (arg == "-t" || arg == "--total") flags.push_back(arg);
            else if (arg == "-l" || arg == "--list") flags.push_back(arg);
            else if (arg == "-w" || arg == "--wide") flags.push_back(arg);
            else if (arg == "-p" || arg == "--pause") flags.push_back(arg);
            else if (arg == "-v" || arg == "--skip-virtual") flags.push_back(arg);
            else if (arg == "-h" || arg == "--help") flags.push_back(arg);
            else showError("Unknown flag: " + arg);
        } else if (arg.find('*') != std::string::npos || arg.find('?') != std::string::npos) { 
            // Handle patterns with wildcards
            if (pattern == "*") pattern = arg;
            else showError("Multiple patterns are not allowed.");
        } else { 
            // Handle directory or file path
            if (dir == ".") dir = arg;
            else showError("Multiple directories are not allowed.");
        }
    }

}

std::optional<std::vector<std::string>> parseVersion(const std::string& text) {
    const auto first = text.find_first_not_of(" \t\r\n");
    const auto last = text.find_last_not_of(" \t\r\n");
    if (first == std::string::npos || last - first + 1 > 64) return std::nullopt;
    std::vector<std::string> parts;
    std::string part;
    for (size_t i = first; i <= last; ++i) {
        const char ch = text[i];
        if (ch >= '0' && ch <= '9') {
            part += ch;
        } else if (ch == '.' && !part.empty()) {
            const auto nonzero = part.find_first_not_of('0');
            parts.push_back(nonzero == std::string::npos ? "0" : part.substr(nonzero));
            part.clear();
        } else {
            return std::nullopt;
        }
    }
    if (part.empty()) return std::nullopt;
    const auto nonzero = part.find_first_not_of('0');
    parts.push_back(nonzero == std::string::npos ? "0" : part.substr(nonzero));
    return parts;
}

int compareVersions(const std::vector<std::string>& left, const std::vector<std::string>& right) {
    const std::string zero = "0";
    for (size_t i = 0; i < std::max(left.size(), right.size()); ++i) {
        const auto& a = i < left.size() ? left[i] : zero;
        const auto& b = i < right.size() ? right[i] : zero;
        if (a.size() != b.size()) return a.size() < b.size() ? -1 : 1;
        if (a != b) return a < b ? -1 : 1;
    }
    return 0;
}

struct VersionCheck {
    std::string status;
    std::string detail;
};

VersionCheck checkLatestVersion() {
    FILE* curl = popen(
        "curl -q --fail --silent --connect-timeout 2 --max-time 3 --max-filesize 1024 "
        "--proto '=https' -- https://kervels.net/colordir/colordir_ver.txt 2>/dev/null", "r");
    if (!curl) {
        return {"Version check unavailable", "Could not start curl."};
    }
    std::string response;
    char buffer[256];
    bool tooLarge = false;
    size_t bytes;
    while ((bytes = std::fread(buffer, 1, sizeof(buffer), curl)) != 0) {
        if (response.size() + bytes <= 1024) response.append(buffer, bytes);
        else tooLarge = true;
    }
    const bool readError = std::ferror(curl);
    const int status = pclose(curl);
    if (readError || status == -1 || !WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        return {"Version check unavailable", "curl is missing or the request failed."};
    }
    const auto latest = tooLarge ? std::nullopt : parseVersion(response);
    const auto current = parseVersion(COLOR_DIR_VERSION);
    if (!latest || !current) {
        return {"Version check unavailable", "Invalid version data."};
    }
    const auto first = response.find_first_not_of(" \t\r\n");
    const auto last = response.find_last_not_of(" \t\r\n");
    std::string message = "Latest version: " + response.substr(first, last - first + 1);
    const int comparison = compareVersions(*current, *latest);
    if (comparison < 0) message += " (update available)";
    else if (comparison == 0) message += " (up to date)";
    else message += " (installed version is newer)";
    return {message, ""};
}

// Main function
int main(int argc, char* argv[]) {
    std::setlocale(LC_CTYPE, "");
    openlog("colordir", LOG_PID, LOG_USER);

    std::string dir, pattern;
    std::vector<std::string> flags;

    parseTargets(argc, argv, dir, pattern, flags);

    // Initialize feature variables based on flags
    bool recursive = false, showTotalSize = false, forceList = false, forceWide = false, screenPause = false;
    bool skipVirtual = false;

    for (const auto& flag : flags) {
        if (flag == "-r" || flag == "--recursive") recursive = true;
        else if (flag == "-t" || flag == "--total") showTotalSize = true;
        else if (flag == "-l" || flag == "--list") forceList = true;
        else if (flag == "-w" || flag == "--wide") forceWide = true;
        else if (flag == "-p" || flag == "--pause") screenPause = true;
        else if (flag == "-v" || flag == "--skip-virtual") skipVirtual = true;
        else if (flag == "-h" || flag == "--help") {
            const int width = terminalSize().width;
            showAboutHeader(width);
            const auto version = checkLatestVersion();
            showAboutVersion(version.status, version.detail, width);
            showAboutScreen(width);
            return 0;
        }
    }

    // Initialize counters
    std::uintmax_t totalFiles = 0;
    int totalDirs = 0;
    std::uintmax_t totalSizeShown = 0;

    ErrorReporter errors;
    Output output(screenPause);
    std::error_code ec;
    auto status = fs::status(dir, ec);
    if (ec) errors.report("Cannot inspect directory", dir, ec);
    else if (!fs::is_directory(status))
        errors.report("Not a directory", dir, std::make_error_code(std::errc::not_a_directory));
    else {
        bool skipVirtualEntries = false;
        if (skipVirtual) {
            const auto absolute = fs::absolute(dir, ec).lexically_normal();
            if (ec) errors.report("Cannot resolve directory", dir, ec);
            else if (isVirtualPath(absolute))
                showError("Cannot list " + dir + " with --skip-virtual");
        }
        if (skipVirtual && !ec) {
            const auto resolved = fs::canonical(dir, ec);
            if (ec) errors.report("Cannot resolve directory", dir, ec);
            else if (isVirtualPath(resolved))
                showError("Cannot list " + dir + " with --skip-virtual");
            else skipVirtualEntries = resolved == "/";
        }
        if (!ec && recursive && showTotalSize) {
            const auto directory = scanRecursiveTotals(dir, pattern, skipVirtualEntries,
                                                        totalFiles, totalDirs, totalSizeShown, errors);
            displayRecursiveTotals(directory, pattern, forceList, forceWide, output);
        } else if (!ec)
            listDirectoryContents(dir, pattern, recursive, showTotalSize, forceList, forceWide,
                                  skipVirtualEntries, totalFiles, totalDirs, totalSizeShown, errors, output);
    }

    if (!output.quit) {
        const std::string color = errors.count ? "\033[1;31m" : "\033[1;32m";
        std::string summary = "Total: Files: " + std::to_string(totalFiles);
        if (showTotalSize) summary += " (total)";
        summary += " | Dirs: " + std::to_string(totalDirs) + " | Size: " + formatSize(totalSizeShown);
        if (showTotalSize) summary += " (total)";
        if (errors.count) {
            summary += " (" + std::to_string(errors.count) +
                (errors.count == 1 ? " error" : " errors") + "; consult journal)";
        }
        const int summaryWidth = static_cast<int>(summary.size());
        std::string separator = color;
        for (int i = 0; i < summaryWidth; ++i) separator += "─";
        output.line(separator + "\033[0m", summaryWidth);
        output.line("\033[0;37m" + summary + "\033[0m", summaryWidth);
    }
    if (output.quit && errors.count) {
        std::cerr << "c: " << errors.count << (errors.count == 1 ? " error" : " errors")
                  << "; consult journal\n";
    }
    closelog();
    return errors.count ? 1 : 0;
}