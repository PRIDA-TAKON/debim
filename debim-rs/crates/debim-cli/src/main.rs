mod args;
mod commands;
mod extension;

use args::{Cli, Commands};
use clap::Parser;
use colored::Colorize;
use std::process;

fn main() {
    let cli = Cli::parse();

    let result = match cli.command {
        Commands::Validate { manifest } => commands::execute_validate(&manifest),
        Commands::Audit { manifest, rules } => commands::execute_audit(&manifest, rules.as_deref()),
        Commands::Qto { manifest, format } => commands::execute_qto(&manifest, &format),
        Commands::Boq { manifest, prices, factor_f, output } => {
            commands::execute_boq(&manifest, prices.as_deref(), factor_f, output.as_deref())
        }
        Commands::Compile { manifest, output, backend } => {
            commands::execute_compile(&manifest, &output, &backend)
        }
        Commands::Import { input, output } => {
            commands::execute_import(&input, &output)
        }
        Commands::Ir { manifest, output, pretty } => commands::execute_ir(&manifest, output.as_deref(), pretty),
        Commands::Ext { subcmd } => commands::execute_ext(subcmd),
        Commands::External(args) => {
            if args.is_empty() {
                eprintln!("{}: No command specified.", "Error".red().bold());
                process::exit(1);
            }
            let ext_name = &args[0];
            let rest_args = &args[1..];
            match extension::run_extension(ext_name, rest_args) {
                Ok(code) => process::exit(code),
                Err(err) => {
                    eprintln!("{}: {}", "Error".red().bold(), err);
                    process::exit(1);
                }
            }
        }
    };

    if let Err(e) = result {
        eprintln!("{}: {}", "Error".red().bold(), e);
        process::exit(1);
    }
}
