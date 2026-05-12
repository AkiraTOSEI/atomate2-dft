#include <iostream>
#include <fstream>
#include <string>
#include <cstdlib>
#include <sys/stat.h>

// complie: g++ -std=c++11 -O2 -Wall -Wextra -o should_skip should_skip.cpp

std::string dbPath() {
    const char* value = std::getenv("SMOACS_DFT_DB_PATH");
    return value ? std::string(value) : std::string();
}

bool recordExists(const std::string& mp_id) {
    const std::string DB_PATH = dbPath();
    if (DB_PATH.empty()) {
        return false;
    }

    std::ifstream file(DB_PATH);
    if (!file.is_open()) {
        return false;
    }
    
    // Look for the mp_id as a JSON key in the database
    // The database structure is: {"mp_id": {record}, ...}
    std::string search_pattern = "\"" + mp_id + "\"";
    std::string line;
    
    while (std::getline(file, line)) {
        if (line.find(search_pattern) != std::string::npos) {
            return true;
        }
    }
    
    return false;
}

bool shouldSkip(const std::string& mp_id) {
    const char* force_rerun = std::getenv("FORCE_RERUN");
    if (force_rerun && std::string(force_rerun) == "1") {
        return false;
    }
    return recordExists(mp_id);
}

void createSkipFile(const std::string& mp_id) {
    mkdir("skip_files", 0755);  // Create directory if it doesn't exist
    std::string skip_file = "skip_files/" + mp_id + ".skip";
    
    std::ofstream file(skip_file.c_str());
    file.close();
    
    std::cout << "スキップファイルを作成しました: " << skip_file << std::endl;
}

int main(int argc, char* argv[]) {
    if (argc != 2) {
        std::cerr << "Usage: " << argv[0] << " <mp_id>" << std::endl;
        return 1;
    }
    
    std::string mp_id = argv[1];
    std::cout << "Processing Materials Project ID: " << mp_id << std::endl;
    const std::string DB_PATH = dbPath();
    if (DB_PATH.empty()) {
        std::cout << "SMOACS_DFT_DB_PATH is not set; skip check is disabled." << std::endl;
        std::cout << "[RUN] " << mp_id << " のDFT計算を開始します。" << std::endl;
        return 0;
    }
    
    if (shouldSkip(mp_id)) {
        std::cout << "[SKIP] " << mp_id << " は既に " << DB_PATH 
                  << " に記録済みのため、DFTをスキップします。" << std::endl;
        createSkipFile(mp_id);
        return 0;
    }
    
    std::cout << "[RUN] " << mp_id << " のDFT計算を開始します。" << std::endl;
    return 0;
}
