use crate::args::ExtCommands;
use crate::extension::manager;

pub fn execute_ext(cmd: ExtCommands) -> Result<(), String> {
    match cmd {
        ExtCommands::List => manager::list_extensions(),
        ExtCommands::Install { target } => manager::install_extension(&target),
        ExtCommands::Link { path } => manager::link_extension(&path),
        ExtCommands::Uninstall { name } => {
            println!("Uninstalling extension {}...", name);
            // Remove from ~/.debim/extensions/<name>
            let ext_dir = manager::get_debim_home().join("extensions").join(&name);
            if ext_dir.exists() {
                std::fs::remove_dir_all(&ext_dir).map_err(|e| format!("Failed to remove {}: {}", ext_dir.display(), e))?;
                println!("Successfully uninstalled extension {}.", name);
            } else {
                println!("Extension {} not found.", name);
            }
            Ok(())
        }
    }
}
