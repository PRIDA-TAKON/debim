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
        Commands::Init { dir, template, force } => commands::execute_init(&dir, &template, force),
        Commands::Schema { format } => commands::execute_schema(&format),
        Commands::Guide { topic } => commands::execute_guide(topic.as_deref()),
        Commands::Validate { manifest, format, strict } => {
            commands::execute_validate(&manifest, &format, strict)
        }
        Commands::Audit { manifest, rules, list_rules, format } => {
            commands::execute_audit(&manifest, rules.as_deref(), list_rules, &format)
        }
        Commands::Physics {
            manifest,
            format,
            tol,
            ground_z,
            anchors,
            allow_lateral,
            no_allow_lateral,
        } => commands::execute_physics(
            &manifest,
            &format,
            tol,
            ground_z,
            &anchors,
            allow_lateral && !no_allow_lateral,
        ),
        Commands::SpaceToWalls {
            manifest,
            output,
            ext_thickness,
            int_thickness,
            auto_doors,
            with_stairs,
            format,
        } => commands::execute_space_to_walls(
            &manifest,
            output.as_deref(),
            ext_thickness,
            int_thickness,
            auto_doors,
            with_stairs,
            &format,
        ),
        Commands::Frame {
            manifest,
            output,
            target,
            floor_mode,
            roof_mode,
            spacing,
            spokes,
            ring_step,
            format,
        } => commands::execute_frame(
            &manifest,
            output.as_deref(),
            &target,
            &floor_mode,
            &roof_mode,
            spacing,
            spokes,
            ring_step,
            &format,
        ),
        Commands::Mcp => commands::execute_mcp(),
        Commands::DxfRead { input, format, output } => {
            commands::execute_dxf_read(&input, &format, output.as_deref())
        }
        Commands::Qto { manifest, format, formulas } => {
            commands::execute_qto(&manifest, &format, formulas.as_deref())
        }
        Commands::Boq { manifest, prices, formulas, specs, factor_f, output, format } => {
            commands::execute_boq(
                &manifest,
                prices.as_deref(),
                formulas.as_deref(),
                specs.as_deref(),
                factor_f,
                output.as_deref(),
                &format,
            )
        }
        Commands::Compile { manifest, output, backend, strict } => {
            commands::execute_compile(&manifest, &output, &backend, strict)
        }
        Commands::Dxf {
            manifest,
            output,
            storey,
            sheet,
            units,
            font,
            font_family,
            scale,
            no_hatch,
            no_dims,
            arch_only,
            blocks_dir,
            grid_ext_mm,
            dim_offset_1_mm,
            dim_offset_2_mm,
            arch_bg,
            strict,
        } => commands::execute_dxf(
            &manifest,
            &output,
            storey.as_deref(),
            sheet.as_deref(),
            &units,
            &font,
            font_family.as_deref(),
            scale,
            no_hatch,
            no_dims,
            arch_only,
            blocks_dir.as_deref(),
            grid_ext_mm,
            dim_offset_1_mm,
            dim_offset_2_mm,
            &arch_bg,
            strict,
        ),
        Commands::Diff { base, target, prices, format } => {
            commands::execute_diff(&base, &target, prices.as_deref(), &format)
        }
        Commands::Calc { manifest, config, format, output } => {
            commands::execute_calc(&manifest, &config, &format, output.as_deref())
        }
        Commands::Spec { subcmd } => match subcmd {
            args::SpecCommands::Compile { manifest, map, output } => {
                commands::execute_spec_compile(&manifest, &map, output.as_deref())
            }
            args::SpecCommands::Audit { manifest, map, format } => {
                commands::execute_spec_audit(&manifest, &map, &format)
            }
            args::SpecCommands::List { map, format } => {
                commands::execute_spec_list(&map, &format)
            }
        },
        Commands::Cost { subcmd } => match subcmd {
            args::CostCommands::Template { manifest, output, currency, format } => {
                commands::execute_cost_template(&manifest, output.as_deref(), &currency, &format)
            }
        },
        Commands::Ingest { input, output, name, format } => {
            commands::execute_ingest(&input, output.as_deref(), name.as_deref(), &format)
        }
        Commands::Ci { subcmd } => match subcmd {
            args::CiCommands::Report { base, head, prices, output, format } => {
                commands::execute_ci_report(&base, &head, prices.as_deref(), output.as_deref(), &format)
            }
        },
        Commands::Schedule { subcmd } => match subcmd {
            args::ScheduleCommands::Solve { input, output, format } => {
                commands::execute_schedule_solve(&input, output.as_deref(), &format)
            }
        },
        Commands::View { manifest, output, template } => {
            commands::execute_view(&manifest, &output, template.as_deref())
        }
        Commands::Import { input, output, engine, strict_geometry } => {
            commands::execute_import(&input, &output, &engine, strict_geometry)
        }
        Commands::Ir { manifest, output, pretty } => commands::execute_ir(&manifest, output.as_deref(), pretty),
        Commands::Summary { manifest, prices, format } => {
            commands::execute_summary(&manifest, prices.as_deref(), &format)
        }
        Commands::Split { manifest, output_dir, by, backup, dry_run } => {
            commands::execute_split(&manifest, output_dir.as_deref(), &by, backup, dry_run)
        }
        Commands::Bundle { manifest, output } => {
            commands::execute_bundle(&manifest, output.as_deref())
        }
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
