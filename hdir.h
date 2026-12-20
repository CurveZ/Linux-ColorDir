// hdir.h 🐧
//
// Header file for ColorDir, a colorful and emoji-enhanced directory listing tool for Linux.
// This file contains function declarations, type definitions, and utility functions used 
// throughout the program.
//
// Author: CurveZero
// Version: 0.3 (Beta)
// Date: May 2025
//

#ifndef HDIR_H
#define HDIR_H

#include <iostream>
#include <iomanip>
#include <vector>
#include <string>
#include <filesystem>
#include <chrono>
#include <ctime>
#include <sstream>
#include <utility>
#include <fnmatch.h>
#include <sys/stat.h>
#include <algorithm>
#include <termios.h>
#include <unistd.h>
#include <sys/ioctl.h>

namespace fs = std::filesystem;

constexpr char COLOR_DIR_VERSION[] = "0.3";

// Enumeration for file types
// Used to categorize files based on their extensions or attributes
enum class FileType {
    Programming,  // Source code or programming-related files
    Text,         // Text documents or configuration files
    Video,        // Video files
    Picture,      // Image files
    Hidden,       // Hidden files or directories
    Executable,   // Executable files
    Compressed,   // Compressed or archive files
    Other         // Files that do not fit into the above categories
};

// Function declarations

// Format file size into a human-readable string (e.g., "1.2 MB")
std::string formatSize(uintmax_t size);

// Display the "About" screen with program information and usage examples
void showAboutHeader(int width);
void showAboutVersion(const std::string& status, const std::string& detail, int width);
void showAboutScreen(int width);

// Function implementations

// Function to format file size into a human-readable string
std::string formatSize(uintmax_t size) {
    if (size < 1024) return std::to_string(size) + " B";
    const char* baseUnits[] = {"KB", "MB", "GB", "TB", "PB", "EB"};
    int unitIndex = -1;
    double reducedSize = size;
    while (reducedSize >= 1024 && unitIndex < 5) {
        reducedSize /= 1024;
        unitIndex++;
    }
    std::ostringstream result;
    result << std::setprecision(4) << reducedSize << " " << baseUnits[unitIndex];
    return result.str();
}

void printHelpLine(const std::string& text, int width, const char* color = "\033[0m") {
    if (text.empty()) {
        std::cout << '\n';
        return;
    }
    if (text.size() <= static_cast<size_t>(width)) {
        std::cout << color << text << "\033[0m\n";
        return;
    }

    const auto first = text.find_first_not_of(' ');
    if (first == std::string::npos) {
        std::cout << '\n';
        return;
    }
    const std::string indent(std::min(first, static_cast<size_t>(width - 1)), ' ');
    size_t pos = first;
    while (pos < text.size()) {
        const auto limit = std::min(text.size(), pos + static_cast<size_t>(width) - indent.size());
        auto end = limit;
        if (limit < text.size() && text[limit] != ' ') {
            const auto space = text.rfind(' ', limit);
            if (space != std::string::npos && space > pos) end = space;
        }
        std::cout << color << indent << text.substr(pos, end - pos) << "\033[0m\n";
        pos = text.find_first_not_of(' ', end);
        if (pos == std::string::npos) break;
    }
}

std::string aboutVersionPrefix() {
    return std::string("  DIRECTORY LISTING // v. beta ") + COLOR_DIR_VERSION;
}

void showAboutHeader(int width) {
    const std::vector<std::string> logo = {
        "  ____      _            ____  _      _ ",
        " / ___|___ | | ___  _ __|  _ \\(_)_ __| |",
        "| |   / _ \\| |/ _ \\| '__| | | | | '__| |",
        "| |__| (_) | | (_) | |  | |_| | | |  |_|",
        " \\____\\___/|_|\\___/|_|  |____/|_|_|  (_)"
    };
    size_t logoWidth = 0;
    for (const auto& line : logo) logoWidth = std::max(logoWidth, line.size());
    if (logoWidth <= static_cast<size_t>(width)) {
        for (const auto& line : logo) printHelpLine(line, width, "\033[1;36m");
    } else {
        printHelpLine("  ColorDir", width, "\033[1;36m");
    }

    const auto prefix = aboutVersionPrefix();
    if (prefix.size() <= static_cast<size_t>(width)) {
        std::cout << "\033[1;32m" << prefix << "\033[0m" << std::flush;
    } else {
        printHelpLine(prefix, width, "\033[1;32m");
        std::cout << std::flush;
    }
}

void showAboutVersion(const std::string& status, const std::string& detail, int width) {
    const auto prefixWidth = aboutVersionPrefix().size();
    if (prefixWidth <= static_cast<size_t>(width) &&
        prefixWidth + 5 + status.size() <= static_cast<size_t>(width)) {
        std::cout << "  |  " << status << '\n';
    } else {
        if (prefixWidth <= static_cast<size_t>(width)) std::cout << '\n';
        printHelpLine("  " + status, width);
    }
    if (!detail.empty()) printHelpLine("  " + detail, width);
}

// Function to display the about screen
void showAboutScreen(int width) {
    printHelpLine("", width);
    printHelpLine("  About 30 years ago, I discovered HotDIR in MS-DOS.", width);
    printHelpLine("  I loved it then; ColorDir brings that feeling back to Linux.", width);
    printHelpLine("  Not a replacement for ls, but a colorful, nostalgic tribute.", width);
    printHelpLine("  CurveZero  |  admin@kervels.net", width);
    printHelpLine("", width);
    printHelpLine("USAGE  c [flags] [directory] [pattern]", width, "\033[1;32m");
    printHelpLine("       Quote wildcards, e.g. c -r \"*.txt\" (include * or ?).", width);
    printHelpLine("OPTIONS", width, "\033[1;32m");

    const std::vector<std::pair<std::string, std::string>> options = {
        {"-l, --list", "Detailed list"}, {"-w, --wide", "Columns"},
        {"-r, --recursive", "Search subdirs"}, {"-t, --total", "Dir sizes & counts"},
        {"-p, --pause", "Pause (Enter/q)"}, {"-h, --help", "Help and updates"},
        {"-v, --skip-virtual", "Skip /proc /sys /dev"}
    };
    size_t labelWidth = 0;
    for (const auto& option : options) labelWidth = std::max(labelWidth, option.first.size());
    std::vector<std::string> rows;
    for (const auto& option : options) {
        rows.push_back("  " + option.first + std::string(labelWidth - option.first.size() + 2, ' ') +
                       option.second);
    }
    size_t leftWidth = 0;
    for (size_t i = 0; i + 1 < rows.size(); i += 2) leftWidth = std::max(leftWidth, rows[i].size());
    size_t pairWidth = 0;
    for (size_t i = 0; i + 1 < rows.size(); i += 2)
        pairWidth = std::max(pairWidth, leftWidth + 3 + rows[i + 1].size() - 2);

    if (pairWidth <= static_cast<size_t>(width)) {
        for (size_t i = 0; i < rows.size(); i += 2) {
            if (i + 1 < rows.size())
                printHelpLine(rows[i] + std::string(leftWidth - rows[i].size() + 3, ' ') +
                              rows[i + 1].substr(2), width, "\033[0;36m");
            else
                printHelpLine(rows[i], width, "\033[0;36m");
        }
    } else {
        for (const auto& row : rows) printHelpLine(row, width, "\033[0;36m");
    }
    printHelpLine("", width);
    printHelpLine("EXAMPLES  c -r \"*.txt\" (find .txt files)   c -p -r /usr (browse with pauses)", width, "\033[1;37m");
    printHelpLine("NOTES  -t scans subfolders; folder links aren't followed; -p needs a terminal.", width);
    printHelpLine("ERRORS  Red means partial results; consult journal: journalctl -t colordir.", width);
}

#endif // HDIR_H
