use colored::Colorize;
use debim_core::{load_manifest, resolve_manifest, to_json_ir_string};
use std::env;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub fn find_extension_executable(ext_name: &str) -> Option<PathBuf> {
    let binary_name = format!("debim-{}", ext_name);
    let python_script_name = format!("debim-{}.py", ext_name);

    // 1. Walk up parent directories looking for .debim/plugins
    if let Ok(mut cur_dir) = env::current_dir() {
        loop {
            let local_plugin_dir = cur_dir.join(".debim").join("plugins");
            if local_plugin_dir.exists() {
                let p_bin = local_plugin_dir.join(&binary_name);
                if p_bin.exists() {
                    return Some(p_bin);
                }
                let p_py = local_plugin_dir.join(&python_script_name);
                if p_py.exists() {
                    return Some(p_py);
                }
            }

            // Also check for extensions/debim-ext-<name>/main.py
            let ext_dir = cur_dir.join("extensions").join(format!("debim-ext-{}", ext_name));
            if ext_dir.exists() {
                let main_py = ext_dir.join("main.py");
                if main_py.exists() {
                    return Some(main_py);
                }
            }
            let ext_dir_alt = cur_dir.join("43-debim").join("extensions").join(format!("debim-ext-{}", ext_name));
            if ext_dir_alt.exists() {
                let main_py = ext_dir_alt.join("main.py");
                if main_py.exists() {
                    return Some(main_py);
                }
            }

            if !cur_dir.pop() {
                break;
            }
        }
    }

    // 2. Check user home ~/.debim/plugins
    if let Some(home) = dirs_home() {
        let user_plugin_dir = home.join(".debim").join("plugins");
        if user_plugin_dir.exists() {
            let p_bin = user_plugin_dir.join(&binary_name);
            if p_bin.exists() {
                return Some(p_bin);
            }
            let p_py = user_plugin_dir.join(&python_script_name);
            if p_py.exists() {
                return Some(p_py);
            }
        }

        // Also check ~/.debim/extensions/<name>/main.py
        let installed_ext_dir = home.join(".debim").join("extensions").join(ext_name);
        if installed_ext_dir.exists() {
            let main_py = installed_ext_dir.join("main.py");
            if main_py.exists() {
                return Some(main_py);
            }
            let main_bin = installed_ext_dir.join(format!("{}.exe", ext_name));
            if main_bin.exists() {
                return Some(main_bin);
            }
        }
    }

    // 3. Check system PATH
    if let Ok(path) = which::which(&binary_name) {
        return Some(path);
    }
    if let Ok(path) = which::which(&python_script_name) {
        return Some(path);
    }

    None
}

pub fn run_extension(ext_name: &str, args: &[String]) -> Result<i32, String> {
    let exe_path = find_extension_executable(ext_name).ok_or_else(|| {
        format!(
            "Extension '{}' not found. You can install it using:\n  {} ext install {}",
            ext_name.yellow(),
            "debim".bold().green(),
            ext_name
        )
    })?;

    // Try to detect manifest from args to resolve JSON IR ahead of time
    let mut manifest_path_opt: Option<PathBuf> = None;
    for arg in args {
        let p = Path::new(arg);
        if let Some(ext) = p.extension().and_then(|e| e.to_str()) {
            if ext == "yaml" || ext == "yml" || ext == "debim" || ext == "json" {
                if p.exists() {
                    manifest_path_opt = Some(p.to_path_buf());
                    break;
                }
            }
        }
    }

    // If no manifest path found in args, look for default project.yaml or house.debim
    if manifest_path_opt.is_none() {
        for default_name in &["project.yaml", "project.json", "house.debim"] {
            let p = Path::new(default_name);
            if p.exists() {
                manifest_path_opt = Some(p.to_path_buf());
                break;
            }
        }
    }

    // Generate JSON IR if manifest exists
    let json_ir = if let Some(m_path) = &manifest_path_opt {
        match load_manifest(m_path) {
            Ok(manifest) => {
                let resolved = resolve_manifest(&manifest);
                to_json_ir_string(&resolved, false).unwrap_or_default()
            }
            Err(e) => {
                eprintln!("{}: Failed to parse manifest: {}", "Warning".yellow().bold(), e);
                String::new()
            }
        }
    } else {
        String::new()
    };

    // Determine command to run (handle .py scripts via python)
    let is_python_script = exe_path.extension().and_then(|e| e.to_str()) == Some("py");
    let mut cmd = if is_python_script {
        // Check for isolated venv in ~/.debim/extensions/<name>/.venv
        let venv_python = if let Some(home) = dirs_home() {
            let py_exe = if cfg!(windows) {
                home.join(".debim").join("extensions").join(ext_name).join(".venv").join("Scripts").join("python.exe")
            } else {
                home.join(".debim").join("extensions").join(ext_name).join(".venv").join("bin").join("python")
            };
            if py_exe.exists() {
                Some(py_exe)
            } else {
                None
            }
        } else {
            None
        };

        let python_cmd = venv_python.unwrap_or_else(|| PathBuf::from("python"));
        let mut c = Command::new(python_cmd);
        c.arg(&exe_path);
        c
    } else {
        Command::new(&exe_path)
    };

    cmd.args(args);
    cmd.stdin(Stdio::piped());
    cmd.stdout(Stdio::inherit());
    cmd.stderr(Stdio::inherit());

    // Inject Environment Variables
    cmd.env("DEBIM_CLI_VERSION", env!("CARGO_PKG_VERSION"));
    cmd.env("DEBIM_IR_VERSION", "1.0.0");
    if let Ok(cwd) = env::current_dir() {
        cmd.env("DEBIM_PROJECT_ROOT", cwd);
    }
    if let Some(m_path) = manifest_path_opt {
        cmd.env("DEBIM_SOURCE_MANIFEST", m_path);
    }

    let mut child = cmd.spawn().map_err(|e| format!("Failed to spawn extension process: {}", e))?;

    // Pipe JSON IR via STDIN
    if !json_ir.is_empty() {
        if let Some(mut stdin) = child.stdin.take() {
            let _ = stdin.write_all(json_ir.as_bytes());
            let _ = stdin.flush();
        }
    }

    let status = child.wait().map_err(|e| format!("Failed to wait for extension process: {}", e))?;
    Ok(status.code().unwrap_or(1))
}

fn dirs_home() -> Option<PathBuf> {
    #[cfg(windows)]
    {
        env::var_os("USERPROFILE").map(PathBuf::from)
    }
    #[cfg(not(windows))]
    {
        env::var_os("HOME").map(PathBuf::from)
    }
}
