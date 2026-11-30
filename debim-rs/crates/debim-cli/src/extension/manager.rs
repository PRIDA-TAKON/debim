use colored::Colorize;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

pub fn get_debim_home() -> PathBuf {
    #[cfg(windows)]
    let home = env::var_os("USERPROFILE").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
    #[cfg(not(windows))]
    let home = env::var_os("HOME").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
    home.join(".debim")
}

pub fn list_extensions() -> Result<(), String> {
    let debim_home = get_debim_home();
    let user_plugins = debim_home.join("plugins");
    let user_extensions = debim_home.join("extensions");
    let local_plugins = Path::new(".debim").join("plugins");

    println!("{}", "Installed debim Extensions:".bold().cyan());
    println!("{}", "--------------------------------------------------".dimmed());

    let mut found = false;

    // 1. Check local plugins
    if local_plugins.exists() {
        if let Ok(entries) = fs::read_dir(local_plugins) {
            for entry in entries.filter_map(|e| e.ok()) {
                let name = entry.file_name().to_string_lossy().to_string();
                if name.starts_with("debim-") {
                    let clean = name.strip_prefix("debim-").unwrap_or(&name);
                    println!("  {} {} (local: {})", "•".green(), clean.bold(), entry.path().display());
                    found = true;
                }
            }
        }
    }

    // 2. Check user plugins
    if user_plugins.exists() {
        if let Ok(entries) = fs::read_dir(user_plugins) {
            for entry in entries.filter_map(|e| e.ok()) {
                let name = entry.file_name().to_string_lossy().to_string();
                if name.starts_with("debim-") {
                    let clean = name.strip_prefix("debim-").unwrap_or(&name);
                    println!("  {} {} ({})", "•".green(), clean.bold(), entry.path().display());
                    found = true;
                }
            }
        }
    }

    // 3. Check installed extensions
    if user_extensions.exists() {
        if let Ok(entries) = fs::read_dir(user_extensions) {
            for entry in entries.filter_map(|e| e.ok()) {
                let name = entry.file_name().to_string_lossy().to_string();
                println!("  {} {} ({})", "•".green(), name.bold(), entry.path().display());
                found = true;
            }
        }
    }

    if !found {
        println!("  {}", "No extensions found.".yellow());
        println!("\n  To install an extension:\n    debim ext install <repo-or-url>");
    }

    println!("{}", "--------------------------------------------------".dimmed());
    Ok(())
}

pub fn install_extension(target: &str) -> Result<(), String> {
    let debim_home = get_debim_home();
    let ext_dir = debim_home.join("extensions");
    fs::create_dir_all(&ext_dir).map_err(|e| format!("Failed to create directory: {}", e))?;

    // Determine repo name from target (e.g. prida/debim-ext-ifc -> ifc)
    let repo_url = if target.starts_with("http://") || target.starts_with("https://") || target.starts_with("git@") {
        target.to_string()
    } else {
        format!("https://github.com/{}.git", target)
    };

    let ext_name = target
        .split('/')
        .last()
        .unwrap_or(target)
        .trim_end_matches(".git")
        .strip_prefix("debim-ext-")
        .unwrap_or(target)
        .strip_prefix("debim-")
        .unwrap_or(target);

    let target_install_dir = ext_dir.join(ext_name);

    if target_install_dir.exists() {
        println!("Extension '{}' already exists at {}. Updating...", ext_name.bold(), target_install_dir.display());
        let _ = Command::new("git")
            .args(["-C", target_install_dir.to_str().unwrap(), "pull"])
            .status();
    } else {
        println!("Cloning extension from {} into {}...", repo_url.cyan(), target_install_dir.display());
        let status = Command::new("git")
            .args(["clone", &repo_url, target_install_dir.to_str().unwrap()])
            .status()
            .map_err(|e| format!("Failed to run git clone: {}", e))?;

        if !status.success() {
            return Err("Git clone failed".to_string());
        }
    }

    // Auto setup Python virtual environment using `uv` if requirements.txt or pyproject.toml exists
    let req_txt = target_install_dir.join("requirements.txt");
    let pyproject = target_install_dir.join("pyproject.toml");

    if req_txt.exists() || pyproject.exists() {
        println!("Detected Python extension. Setting up isolated environment via uv...");
        let venv_dir = target_install_dir.join(".venv");

        let uv_status = Command::new("uv")
            .args(["venv", venv_dir.to_str().unwrap()])
            .status();

        if let Ok(s) = uv_status {
            if s.success() {
                if req_txt.exists() {
                    let _ = Command::new("uv")
                        .args(["pip", "install", "-r", req_txt.to_str().unwrap(), "--directory", target_install_dir.to_str().unwrap()])
                        .status();
                } else if pyproject.exists() {
                    let _ = Command::new("uv")
                        .args(["pip", "install", "-e", target_install_dir.to_str().unwrap()])
                        .status();
                }
            }
        }
    }

    println!("{} Successfully installed extension '{}'!", "✓".green().bold(), ext_name.bold());
    println!("You can now use it directly: {} {} ...", "debim".bold(), ext_name.cyan());
    Ok(())
}

pub fn link_extension(source_path: &Path) -> Result<(), String> {
    let debim_home = get_debim_home();
    let plugins_dir = debim_home.join("plugins");
    fs::create_dir_all(&plugins_dir).map_err(|e| format!("Failed to create plugins directory: {}", e))?;

    let abs_source = source_path.canonicalize().map_err(|e| format!("Invalid path: {}", e))?;
    let file_name = abs_source.file_name().ok_or("Invalid filename")?.to_string_lossy().to_string();

    let target_dest = plugins_dir.join(&file_name);

    #[cfg(windows)]
    {
        // Copy or hard link on Windows
        if abs_source.is_dir() {
            println!("Linking extension directory {} to {}", abs_source.display(), target_dest.display());
            // Create junction or symlink if permitted, else copy
            let _ = Command::new("cmd")
                .args(["/c", "mklink", "/J", target_dest.to_str().unwrap(), abs_source.to_str().unwrap()])
                .status();
        } else {
            let _ = fs::copy(&abs_source, &target_dest);
        }
    }

    #[cfg(not(windows))]
    {
        let _ = std::os::unix::fs::symlink(&abs_source, &target_dest);
    }

    println!("{} Successfully linked '{}' into {}", "✓".green().bold(), file_name.bold(), plugins_dir.display());
    Ok(())
}
