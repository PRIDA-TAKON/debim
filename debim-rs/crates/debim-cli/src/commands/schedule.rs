use colored::Colorize;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::Path;

#[derive(Debug, Clone, Deserialize)]
pub struct ProgressLogEntry {
    pub date: String,
    pub percent: f64,
    #[serde(default)]
    #[allow(dead_code)]
    pub notes: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Milestone {
    pub id: String,
    pub name: String,
    #[serde(default)]
    pub payment_percent: Option<f64>,
    #[serde(default)]
    #[allow(dead_code)]
    pub payment_amount: Option<f64>,
    #[serde(default)]
    pub required_activities: Vec<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct CrashingActivity {
    pub id: String,
    #[allow(dead_code)]
    pub name: String,
    #[serde(default)]
    #[allow(dead_code)]
    pub element_ids: Vec<String>,
    #[serde(default)]
    pub predecessors: Vec<String>,
    pub normal_duration: i64,
    pub crash_duration: i64,
    #[serde(default)]
    pub normal_cost: f64,
    #[serde(default)]
    pub crash_cost: f64,
    #[serde(default)]
    pub cost_weight: Option<f64>,
    #[serde(default = "default_status")]
    pub status: String,
    #[serde(default)]
    pub progress_percent: f64,
    #[serde(default)]
    pub progress_log: Vec<ProgressLogEntry>,
}

fn default_status() -> String {
    "NOT_STARTED".to_string()
}

#[derive(Debug, Clone, Deserialize)]
pub struct CrashingManifest {
    pub project_id: String,
    #[serde(default)]
    pub as_of_date: Option<String>,
    #[serde(default)]
    pub overhead_per_day: f64,
    #[serde(default)]
    pub max_budget: Option<f64>,
    #[serde(default)]
    pub milestones: Vec<Milestone>,
    #[serde(default)]
    pub activities: Vec<CrashingActivity>,
}

#[derive(Debug, Clone, Serialize)]
pub struct MilestoneResult {
    pub id: String,
    pub name: String,
    pub payment_percent: f64,
    pub planned_completion_day: i64,
    pub actual_completion_day: Option<i64>,
    pub is_completed: bool,
    pub billing_status: String,
    pub required_activities: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Default)]
pub struct SCurveData {
    pub dates: Vec<String>,
    pub planned_early_percent: Vec<f64>,
    pub planned_late_percent: Vec<f64>,
    pub actual_percent: Vec<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ActivityScheduleResult {
    pub id: String,
    pub start_day: i64,
    pub finish_day: i64,
    pub duration: i64,
    pub crashed_days: i64,
    pub added_cost: f64,
    pub is_critical: bool,
    pub progress_percent: f64,
    pub status: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ScheduleResult {
    pub project_id: String,
    pub status: String,
    pub total_duration: i64,
    pub total_direct_cost: f64,
    pub total_indirect_cost: f64,
    pub total_cost: f64,
    pub overall_progress_percent: f64,
    pub critical_path: Vec<String>,
    pub activities: BTreeMap<String, ActivityScheduleResult>,
    pub milestones: Vec<MilestoneResult>,
    pub s_curve: SCurveData,
}

fn round2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

// Pure-Rust Gregorian calendar date conversion (Howard Hinnant's civil algorithm).
fn days_from_civil(y: i64, m: u32, d: u32) -> i64 {
    let y = y - if m <= 2 { 1 } else { 0 };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = (y - era * 400) as u64;
    let mp = if m > 2 { m - 3 } else { m + 9 } as u64;
    let doy = (153 * mp + 2) / 5 + d as u64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe as i64 - 719468
}

fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = (z - era * 146097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = y + if m <= 2 { 1 } else { 0 };
    (y, m as u32, d as u32)
}

fn parse_ymd(s: &str) -> Option<(i64, u32, u32)> {
    let s = s.trim();
    if s.len() < 10 {
        return None;
    }
    let bytes = s.as_bytes();
    if bytes[4] != b'-' || bytes[7] != b'-' {
        return None;
    }
    let y: i64 = s[0..4].parse().ok()?;
    let m: u32 = s[5..7].parse().ok()?;
    let d: u32 = s[8..10].parse().ok()?;
    if (1..=12).contains(&m) && (1..=31).contains(&d) {
        Some((y, m, d))
    } else {
        None
    }
}

fn parse_date_to_day(date_str: &str, start_date_str: Option<&str>) -> Option<i64> {
    let s = date_str.trim();
    if s.is_empty() {
        return None;
    }
    if let Ok(n) = s.parse::<i64>() {
        return Some(n);
    }
    if s.to_ascii_lowercase().starts_with("day ") {
        if let Some(tok) = s.split_whitespace().nth(1) {
            if let Ok(n) = tok.parse::<i64>() {
                return Some(n);
            }
        }
    }
    if let Some(start) = start_date_str {
        if let (Some((y1, m1, d1)), Some((y0, m0, d0))) = (parse_ymd(s), parse_ymd(start)) {
            return Some(days_from_civil(y1, m1, d1) - days_from_civil(y0, m0, d0));
        }
    }
    None
}

/// Runs CPM forward and backward passes for the given activity durations.
fn run_cpm(
    activities: &[CrashingActivity],
    durations: &[i64],
    preds: &[Vec<usize>],
    succs: &[Vec<usize>],
) -> (Vec<i64>, Vec<i64>, Vec<i64>, Vec<i64>, i64) {
    let n = activities.len();
    let mut es = vec![0i64; n];
    let mut ef = durations.to_vec();

    let mut changed = true;
    while changed {
        changed = false;
        for i in 0..n {
            if let Some(max_p) = preds[i].iter().map(|&p| ef[p]).max() {
                if max_p != es[i] {
                    es[i] = max_p;
                    ef[i] = max_p + durations[i];
                    changed = true;
                }
            }
        }
    }

    let total_dur = ef.iter().copied().max().unwrap_or(0);
    let mut lf = vec![total_dur; n];
    let mut ls: Vec<i64> = durations.iter().map(|&d| total_dur - d).collect();

    changed = true;
    while changed {
        changed = false;
        for i in 0..n {
            if let Some(min_s) = succs[i].iter().map(|&s| ls[s]).min() {
                if min_s != lf[i] {
                    lf[i] = min_s;
                    ls[i] = min_s - durations[i];
                    changed = true;
                }
            }
        }
    }

    (es, ef, ls, lf, total_dur)
}

/// Finds a minimum-cost set of crashable critical activities whose crashing by 1 day
/// reduces the overall project duration by 1 day.
/// Uses exact dynamic min-cut via branch-and-bound over critical edges (handles parallel paths cleanly).
fn find_best_crash_cut(
    activities: &[CrashingActivity],
    crashed: &[i64],
    unit_costs: &[f64],
    durations: &[i64],
    preds: &[Vec<usize>],
    succs: &[Vec<usize>],
) -> Option<(Vec<usize>, f64)> {
    let (es, _ef, ls, _lf, total_dur) = run_cpm(activities, durations, preds, succs);
    if total_dur <= 0 {
        return None;
    }

    let max_crash: Vec<i64> = activities
        .iter()
        .map(|a| a.normal_duration - a.crash_duration)
        .collect();

    // Candidate crashable critical activities.
    let crit_nodes: Vec<usize> = (0..activities.len())
        .filter(|&i| ls[i] == es[i])
        .collect();
    let crit_set: HashSet<usize> = crit_nodes.iter().copied().collect();

    // Collect all source->sink paths inside the critical subgraph (capped for safety on huge graphs).
    let starts: Vec<usize> = crit_nodes
        .iter()
        .copied()
        .filter(|&i| es[i] == 0)
        .collect();
    let ends: HashSet<usize> = crit_nodes
        .iter()
        .copied()
        .filter(|&i| es[i] + durations[i] == total_dur)
        .collect();

    // Build all critical paths (only nodes on critical paths).
    let mut paths: Vec<Vec<usize>> = Vec::new();
    let mut stack: Vec<(usize, Vec<usize>)> = starts.into_iter().map(|s| (s, vec![s])).collect();
    while let Some((u, path)) = stack.pop() {
        if paths.len() >= 256 {
            break;
        }
        if ends.contains(&u) {
            paths.push(path);
            continue;
        }
        for &v in &succs[u] {
            if crit_set.contains(&v) && es[u] + durations[u] == es[v] && !path.contains(&v) {
                let mut np = path.clone();
                np.push(v);
                stack.push((v, np));
            }
        }
    }

    if paths.is_empty() {
        return None;
    }

    // Check if every critical path has at least one crashable activity.
    let crashable: HashSet<usize> = crit_nodes
        .iter()
        .copied()
        .filter(|&i| crashed[i] < max_crash[i])
        .collect();
    for p in &paths {
        if !p.iter().any(|node| crashable.contains(node)) {
            return None;
        }
    }

    // Exact hitting-set branch-and-bound for minimum-cost cut.
    let mut best_cost = f64::INFINITY;
    let mut best_set: Vec<usize> = Vec::new();

    fn search(
        paths: &[Vec<usize>],
        covered: &mut Vec<bool>,
        chosen: &mut Vec<usize>,
        cur_cost: f64,
        best_cost: &mut f64,
        best_set: &mut Vec<usize>,
        crashable: &HashSet<usize>,
        unit_costs: &[f64],
    ) {
        if cur_cost >= *best_cost - 1e-9 {
            return;
        }
        let next_idx = covered.iter().position(|&c| !c);
        let Some(pidx) = next_idx else {
            *best_cost = cur_cost;
            *best_set = chosen.clone();
            return;
        };

        let mut cands: Vec<usize> = paths[pidx]
            .iter()
            .copied()
            .filter(|n| crashable.contains(n))
            .collect();
        cands.sort_by(|&a, &b| unit_costs[a].partial_cmp(&unit_costs[b]).unwrap_or(std::cmp::Ordering::Equal));

        for node in cands {
            let mut newly_covered = Vec::new();
            for (i, p) in paths.iter().enumerate() {
                if !covered[i] && p.contains(&node) {
                    covered[i] = true;
                    newly_covered.push(i);
                }
            }
            chosen.push(node);
            search(
                paths,
                covered,
                chosen,
                cur_cost + unit_costs[node],
                best_cost,
                best_set,
                crashable,
                unit_costs,
            );
            chosen.pop();
            for i in newly_covered {
                covered[i] = false;
            }
        }
    }

    let mut covered = vec![false; paths.len()];
    let mut chosen = Vec::new();
    search(
        &paths,
        &mut covered,
        &mut chosen,
        0.0,
        &mut best_cost,
        &mut best_set,
        &crashable,
        unit_costs,
    );

    if best_cost.is_finite() {
        Some((best_set, best_cost))
    } else {
        None
    }
}

pub fn solve_schedule(manifest: &CrashingManifest) -> ScheduleResult {
    let activities = &manifest.activities;
    let n = activities.len();

    if n == 0 {
        return ScheduleResult {
            project_id: manifest.project_id.clone(),
            status: "OPTIMAL".to_string(),
            total_duration: 0,
            total_direct_cost: 0.0,
            total_indirect_cost: 0.0,
            total_cost: 0.0,
            overall_progress_percent: 0.0,
            critical_path: Vec::new(),
            activities: BTreeMap::new(),
            milestones: Vec::new(),
            s_curve: SCurveData {
                dates: vec!["Day 0".to_string()],
                planned_early_percent: vec![100.0],
                planned_late_percent: vec![100.0],
                actual_percent: vec![100.0],
            },
        };
    }

    let id_to_idx: HashMap<&str, usize> = activities
        .iter()
        .enumerate()
        .map(|(i, a)| (a.id.as_str(), i))
        .collect();

    let mut preds = vec![Vec::new(); n];
    let mut succs = vec![Vec::new(); n];
    for (j, a) in activities.iter().enumerate() {
        for p in &a.predecessors {
            if let Some(&pi) = id_to_idx.get(p.as_str()) {
                preds[j].push(pi);
                succs[pi].push(j);
            }
        }
    }

    let unit_costs: Vec<f64> = activities
        .iter()
        .map(|a| {
            let max_c = a.normal_duration - a.crash_duration;
            if max_c > 0 {
                (a.crash_cost - a.normal_cost) / max_c as f64
            } else {
                0.0
            }
        })
        .collect();

    let mut crashed = vec![0i64; n];
    let mut durations: Vec<i64> = activities.iter().map(|a| a.normal_duration).collect();
    let overhead = manifest.overhead_per_day;

    // Iteratively crash the minimum-cost critical cut while it reduces total cost (cut_cost <= overhead).
    loop {
        let Some((cut, cut_cost)) =
            find_best_crash_cut(activities, &crashed, &unit_costs, &durations, &preds, &succs)
        else {
            break;
        };
        if cut_cost < overhead - 1e-9 {
            for idx in cut {
                crashed[idx] += 1;
                durations[idx] = (activities[idx].normal_duration - crashed[idx])
                    .max(activities[idx].crash_duration);
            }
        } else {
            break;
        }
    }

    let (es, ef, ls, lf, total_duration) = run_cpm(activities, &durations, &preds, &succs);

    let mut critical_path = Vec::new();
    let mut activity_results = BTreeMap::new();
    let mut total_direct_cost = 0.0;
    let mut weights = vec![0.0; n];
    let mut total_weight = 0.0;

    for i in 0..n {
        let a = &activities[i];
        let c_days = crashed[i];
        let add_cost = round2(c_days as f64 * unit_costs[i]);
        total_direct_cost += a.normal_cost + add_cost;

        let is_crit = ls[i] - es[i] == 0;
        if is_crit {
            critical_path.push(a.id.clone());
        }

        let w = a.cost_weight.unwrap_or(a.normal_cost);
        weights[i] = w;
        total_weight += w;

        activity_results.insert(
            a.id.clone(),
            ActivityScheduleResult {
                id: a.id.clone(),
                start_day: es[i],
                finish_day: ef[i],
                duration: durations[i],
                crashed_days: c_days,
                added_cost: add_cost,
                is_critical: is_crit,
                progress_percent: a.progress_percent,
                status: a.status.clone(),
            },
        );
    }

    if total_weight <= 0.0 {
        total_weight = n as f64;
        weights.fill(1.0);
    }

    let overall_progress = {
        let mut acc = 0.0;
        for i in 0..n {
            let pct = if activities[i].status == "COMPLETED" {
                100.0
            } else {
                activities[i].progress_percent
            };
            acc += weights[i] * (pct / 100.0);
        }
        round2((acc / total_weight) * 100.0)
    };

    let total_indirect_cost = round2(total_duration as f64 * overhead);
    let total_direct_cost = round2(total_direct_cost);
    let total_cost = round2(total_direct_cost + total_indirect_cost);

    let status = match manifest.max_budget {
        Some(budget) if total_cost > budget + 1e-2 => "INFEASIBLE".to_string(),
        _ => "OPTIMAL".to_string(),
    };

    // Compute S-Curve
    let start_date_str = manifest.as_of_date.as_deref();
    let start_days = start_date_str.and_then(parse_ymd).map(|(y, m, d)| days_from_civil(y, m, d));

    let mut dates = Vec::with_capacity((total_duration + 1) as usize);
    let mut planned_early_percent = Vec::with_capacity((total_duration + 1) as usize);
    let mut planned_late_percent = Vec::with_capacity((total_duration + 1) as usize);
    let mut actual_percent = Vec::with_capacity((total_duration + 1) as usize);

    let timelines: Vec<BTreeMap<i64, f64>> = activities
        .iter()
        .map(|a| {
            let mut map = BTreeMap::new();
            for e in &a.progress_log {
                if let Some(day_idx) = parse_date_to_day(&e.date, start_date_str) {
                    map.insert(day_idx, e.percent);
                }
            }
            map
        })
        .collect();

    for d in 0..=total_duration {
        if let Some(sd) = start_days {
            let (y, m, day) = civil_from_days(sd + d);
            dates.push(format!("{:04}-{:02}-{:02}", y, m, day));
        } else {
            dates.push(format!("Day {}", d));
        }

        let mut early_w = 0.0;
        let mut late_w = 0.0;
        let mut actual_w = 0.0;

        for i in 0..n {
            let w = weights[i];
            let dur = durations[i];

            if d >= ef[i] {
                early_w += w;
            } else if d > es[i] {
                early_w += if dur > 0 {
                    w * ((d - es[i]) as f64 / dur as f64)
                } else {
                    w
                };
            }

            if d >= lf[i] {
                late_w += w;
            } else if d > ls[i] {
                late_w += if dur > 0 {
                    w * ((d - ls[i]) as f64 / dur as f64)
                } else {
                    w
                };
            }

            let act_pct = if !timelines[i].is_empty() {
                timelines[i]
                    .range(..=d)
                    .next_back()
                    .map(|(_, &p)| p)
                    .unwrap_or(0.0)
            } else {
                let target = if activities[i].status == "COMPLETED" {
                    100.0
                } else {
                    activities[i].progress_percent
                };
                if d <= es[i] || target <= 0.0 {
                    0.0
                } else if d >= ef[i] || dur <= 0 {
                    target
                } else {
                    target * ((d - es[i]) as f64 / dur as f64).min(1.0)
                }
            };
            actual_w += w * (act_pct / 100.0);
        }

        planned_early_percent.push(round2(((early_w / total_weight) * 100.0).clamp(0.0, 100.0)));
        planned_late_percent.push(round2(((late_w / total_weight) * 100.0).clamp(0.0, 100.0)));
        actual_percent.push(round2(((actual_w / total_weight) * 100.0).clamp(0.0, 100.0)));
    }

    // Evaluate milestones
    let milestones = manifest
        .milestones
        .iter()
        .map(|ms| {
            let payment_percent = ms.payment_percent.unwrap_or(0.0);
            let (planned_day, is_completed) = if ms.required_activities.is_empty() {
                (0, true)
            } else {
                let pday = ms
                    .required_activities
                    .iter()
                    .filter_map(|aid| activity_results.get(aid).map(|r| r.finish_day))
                    .max()
                    .unwrap_or(0);
                let comp = ms.required_activities.iter().all(|aid| {
                    activity_results
                        .get(aid)
                        .map(|r| r.progress_percent >= 100.0 || r.status == "COMPLETED")
                        .unwrap_or(false)
                });
                (pday, comp)
            };
            MilestoneResult {
                id: ms.id.clone(),
                name: ms.name.clone(),
                payment_percent,
                planned_completion_day: planned_day,
                actual_completion_day: if is_completed { Some(planned_day) } else { None },
                is_completed,
                billing_status: if is_completed {
                    "READY_FOR_BILLING".to_string()
                } else {
                    "PENDING".to_string()
                },
                required_activities: ms.required_activities.clone(),
            }
        })
        .collect();

    ScheduleResult {
        project_id: manifest.project_id.clone(),
        status,
        total_duration,
        total_direct_cost,
        total_indirect_cost,
        total_cost,
        overall_progress_percent: overall_progress,
        critical_path,
        activities: activity_results,
        milestones,
        s_curve: SCurveData {
            dates,
            planned_early_percent,
            planned_late_percent,
            actual_percent,
        },
    }
}

pub fn execute_schedule_solve(
    input_path: &Path,
    output_path: Option<&Path>,
    format: &str,
) -> Result<(), String> {
    if !input_path.exists() {
        return Err(format!("Schedule file not found: {}", input_path.display()));
    }

    let raw = fs::read_to_string(input_path)
        .map_err(|e| format!("Failed to read schedule file '{}': {}", input_path.display(), e))?;
    let manifest: CrashingManifest = serde_yaml::from_str(&raw)
        .or_else(|_| serde_json::from_str(&raw))
        .map_err(|e| format!("Failed to parse schedule manifest: {}", e))?;

    let result = solve_schedule(&manifest);

    if format.eq_ignore_ascii_case("json") || output_path.is_some() {
        let json = serde_json::to_string_pretty(&result).map_err(|e| e.to_string())? + "\n";
        if let Some(out) = output_path {
            if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty()) {
                fs::create_dir_all(parent)
                    .map_err(|e| format!("Failed to create output directory: {}", e))?;
            }
            fs::write(out, &json)
                .map_err(|e| format!("Failed to write '{}': {}", out.display(), e))?;
            println!(
                "{} Schedule solved ({}, {} days, total cost {:.2}) -> {}",
                "✓".green().bold(),
                result.status.cyan().bold(),
                result.total_duration,
                result.total_cost,
                out.display().to_string().bold().cyan()
            );
            return Ok(());
        }
        print!("{}", json);
        return Ok(());
    }

    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    println!(
        "{} 4D Schedule Crashing & CPM Report: {} [{}]",
        "📅".bold(),
        result.project_id.bold().cyan(),
        result.status.green().bold()
    );
    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    println!("  • Total Duration  : {} days", result.total_duration);
    println!("  • Direct Cost     : {:.2}", result.total_direct_cost);
    println!("  • Indirect Cost   : {:.2}", result.total_indirect_cost);
    println!("  • Total Cost      : {:.2}", result.total_cost);
    println!(
        "  • Overall Progress: {:.2}%",
        result.overall_progress_percent
    );
    println!("  • Critical Path   : {}", result.critical_path.join(" -> "));
    println!(
        "{}",
        "-------------------------------------------------------------------------".dimmed()
    );
    println!(
        "  {:<10} {:>6} {:>6} {:>6} {:>7} {:>10} {:<8}",
        "Activity", "Start", "End", "Dur", "Crash", "AddCost", "Crit?"
    );
    for a in result.activities.values() {
        println!(
            "  {:<10} {:>6} {:>6} {:>6} {:>7} {:>10.2} {:<8}",
            a.id,
            a.start_day,
            a.finish_day,
            a.duration,
            a.crashed_days,
            a.added_cost,
            if a.is_critical { "YES" } else { "no" }
        );
    }
    if !result.milestones.is_empty() {
        println!(
            "{}",
            "-------------------------------------------------------------------------".dimmed()
        );
        println!("  Milestones:");
        for m in &result.milestones {
            println!(
                "    - {} ({}): Day {} | {:.1}% | {}",
                m.id, m.name, m.planned_completion_day, m.payment_percent, m.billing_status
            );
        }
    }
    println!(
        "{}",
        "=========================================================================".dimmed()
    );

    Ok(())
}
