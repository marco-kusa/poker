use postflop_solver::*;
use serde::{Deserialize, Serialize};
use std::io::{self, BufRead, Write};

#[derive(Deserialize)]
struct SolveRequest {
    #[serde(default)]
    cmd: Option<String>,
    #[serde(default)]
    street: String,
    #[serde(default)]
    flop: String,
    #[serde(default)]
    turn: Option<String>,
    #[serde(default)]
    river: Option<String>,
    #[serde(default)]
    oop_range: String,
    #[serde(default)]
    ip_range: String,
    #[serde(default)]
    starting_pot: i32,
    #[serde(default)]
    effective_stack: i32,
    #[serde(default)]
    hero_is_ip: bool,
    #[serde(default)]
    hero_hand: String,
    #[serde(default)]
    facing_bet: i32,
    #[serde(default)]
    checked_to: bool,
    #[serde(default = "default_max_iters")]
    max_iterations: u32,
    #[serde(default = "default_target_exp")]
    target_exploitability_pct: f32,
}

fn default_max_iters() -> u32 {
    120
}

fn default_target_exp() -> f32 {
    0.01
}

#[derive(Serialize)]
struct ActionProb {
    action: String,
    amount: i32,
    prob: f32,
}

#[derive(Serialize)]
struct SolveResponse {
    ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pong: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    exploitability: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    actions: Option<Vec<ActionProb>>,
}

fn action_to_kind_and_amt(act: Action) -> (String, i32) {
    match act {
        Action::None => ("None".to_string(), 0),
        Action::Fold => ("Fold".to_string(), 0),
        Action::Check => ("Check".to_string(), 0),
        Action::Call => ("Call".to_string(), 0),
        Action::Bet(x) => ("Bet".to_string(), x),
        Action::Raise(x) => ("Raise".to_string(), x),
        Action::AllIn(x) => ("AllIn".to_string(), x),
        Action::Chance(_) => ("Chance".to_string(), 0),
    }
}

fn find_closest_bet_idx(actions: &[Action], target_amt: i32) -> Option<usize> {
    let mut best_idx = None;
    let mut best_diff = i32::MAX;
    for (i, &act) in actions.iter().enumerate() {
        let amt = match act {
            Action::Bet(x) | Action::Raise(x) | Action::AllIn(x) => x,
            _ => continue,
        };
        let diff = (amt - target_amt).abs();
        if diff < best_diff {
            best_diff = diff;
            best_idx = Some(i);
        }
    }
    best_idx
}

fn handle_solve(req: SolveRequest) -> SolveResponse {
    if req.cmd.as_deref() == Some("ping") {
        return SolveResponse {
            ok: true,
            pong: Some(true),
            error: None,
            exploitability: None,
            actions: None,
        };
    }

    let initial_state = match req.street.as_str() {
        "Flop" => BoardState::Flop,
        "Turn" => BoardState::Turn,
        "River" => BoardState::River,
        other => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("Unsupported street: {}", other)),
                exploitability: None,
                actions: None,
            };
        }
    };

    let flop = match flop_from_str(&req.flop) {
        Ok(f) => f,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("Invalid flop '{}': {}", req.flop, e)),
                exploitability: None,
                actions: None,
            };
        }
    };

    let turn = match (&initial_state, &req.turn) {
        (BoardState::Flop, _) => NOT_DEALT,
        (_, Some(t)) if !t.is_empty() => match card_from_str(t) {
            Ok(c) => c,
            Err(e) => {
                return SolveResponse {
                    ok: false,
                    pong: None,
                    error: Some(format!("Invalid turn '{}': {}", t, e)),
                    exploitability: None,
                    actions: None,
                };
            }
        },
        _ => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some("Missing turn card".to_string()),
                exploitability: None,
                actions: None,
            };
        }
    };

    let river = match (&initial_state, &req.river) {
        (BoardState::River, Some(r)) if !r.is_empty() => match card_from_str(r) {
            Ok(c) => c,
            Err(e) => {
                return SolveResponse {
                    ok: false,
                    pong: None,
                    error: Some(format!("Invalid river '{}': {}", r, e)),
                    exploitability: None,
                    actions: None,
                };
            }
        },
        (BoardState::River, _) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some("Missing river card".to_string()),
                exploitability: None,
                actions: None,
            };
        }
        _ => NOT_DEALT,
    };

    let oop_range: Range = match req.oop_range.parse() {
        Ok(r) => r,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("Invalid oop_range: {}", e)),
                exploitability: None,
                actions: None,
            };
        }
    };
    let ip_range: Range = match req.ip_range.parse() {
        Ok(r) => r,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("Invalid ip_range: {}", e)),
                exploitability: None,
                actions: None,
            };
        }
    };

    let pot = req.starting_pot.max(2);
    let eff_stack = req.effective_stack.max(1);

    // Build clean, compact bet sizings (include exact facing_bet% if facing a bet)
    let mut primary_bets = match initial_state {
        BoardState::Flop => vec!["33%".to_string(), "75%".to_string()],
        BoardState::Turn => vec!["50%".to_string(), "100%".to_string(), "a".to_string()],
        BoardState::River => vec!["33%".to_string(), "75%".to_string(), "125%".to_string(), "a".to_string()],
    };
    if req.facing_bet > 0 && req.facing_bet < eff_stack {
        let pct = ((req.facing_bet as f64 / pot as f64) * 100.0).round() as i32;
        if pct >= 10 && pct <= 300 {
            let tag = format!("{}%", pct);
            if !primary_bets.contains(&tag) {
                primary_bets.insert(0, tag);
            }
        }
    }
    let bet_str = primary_bets.join(", ");
    let raise_str = match initial_state {
        BoardState::Flop => "2.5x",
        BoardState::Turn => "2.5x",
        BoardState::River => "2.5x, a",
    };

    let primary_opts = match BetSizeOptions::try_from((bet_str.as_str(), raise_str)) {
        Ok(o) => o,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("Invalid bet sizes: {}", e)),
                exploitability: None,
                actions: None,
            };
        }
    };
    // Leaner later-street sizes for fast real-time Flop solves
    let flop_later_opts = BetSizeOptions::try_from(("66%", "a")).unwrap();
    let later_opts = BetSizeOptions::try_from(("66%, a", "2.5x")).unwrap();

    let (flop_sizes, turn_sizes, river_sizes) = match initial_state {
        BoardState::Flop => (
            [primary_opts.clone(), primary_opts.clone()],
            [flop_later_opts.clone(), flop_later_opts.clone()],
            [flop_later_opts.clone(), flop_later_opts],
        ),
        BoardState::Turn => (
            [later_opts.clone(), later_opts.clone()],
            [primary_opts.clone(), primary_opts.clone()],
            [later_opts.clone(), later_opts],
        ),
        BoardState::River => (
            [later_opts.clone(), later_opts.clone()],
            [later_opts.clone(), later_opts],
            [primary_opts.clone(), primary_opts],
        ),
    };

    let card_config = CardConfig {
        range: [oop_range, ip_range],
        flop,
        turn,
        river,
    };

    let tree_config = TreeConfig {
        initial_state,
        starting_pot: pot,
        effective_stack: eff_stack,
        rake_rate: 0.0,
        rake_cap: 0.0,
        flop_bet_sizes: flop_sizes,
        turn_bet_sizes: turn_sizes,
        river_bet_sizes: river_sizes,
        turn_donk_sizes: None,
        river_donk_sizes: None,
        add_allin_threshold: 1.5,
        force_allin_threshold: 0.15,
        merging_threshold: 0.12,
    };

    let action_tree = match ActionTree::new(tree_config) {
        Ok(t) => t,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("ActionTree error: {}", e)),
                exploitability: None,
                actions: None,
            };
        }
    };

    let mut game = match PostFlopGame::with_config(card_config, action_tree) {
        Ok(g) => g,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("PostFlopGame error: {}", e)),
                exploitability: None,
                actions: None,
            };
        }
    };

    let (mem_uncomp, mem_comp) = game.memory_usage();
    let max_bytes: u64 = 1_200_000_000; // 1.2 GB safety cap
    if mem_comp > max_bytes {
        return SolveResponse {
            ok: false,
            pong: None,
            error: Some(format!("Tree too large ({} bytes)", mem_comp)),
            exploitability: None,
            actions: None,
        };
    }
    game.allocate_memory(mem_uncomp > 200_000_000);

    let target_exp = (pot as f32) * req.target_exploitability_pct.max(0.002);
    let exp = solve(&mut game, req.max_iterations, target_exp, false);

    // Navigate the solved tree to the hero's exact decision node on this street
    if req.hero_is_ip {
        if req.checked_to && req.facing_bet <= 0 {
            let acts = game.available_actions();
            if let Some(chk_idx) = acts.iter().position(|a| matches!(a, Action::Check)) {
                game.play(chk_idx);
            }
        } else if req.facing_bet > 0 {
            let acts = game.available_actions();
            if let Some(bet_idx) = find_closest_bet_idx(&acts, req.facing_bet) {
                game.play(bet_idx);
            }
        }
    } else if req.facing_bet > 0 {
        // OOP checked, IP bet facing_bet, now OOP responds
        let acts0 = game.available_actions();
        if let Some(chk_idx) = acts0.iter().position(|a| matches!(a, Action::Check)) {
            game.play(chk_idx);
            let acts1 = game.available_actions();
            if let Some(bet_idx) = find_closest_bet_idx(&acts1, req.facing_bet) {
                game.play(bet_idx);
            }
        }
    }

    let player = game.current_player();
    let private_cards = game.private_cards(player);
    let card_strs = match holes_to_strings(private_cards) {
        Ok(s) => s,
        Err(e) => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("holes_to_strings error: {}", e)),
                exploitability: None,
                actions: None,
            };
        }
    };

    // Match hero_hand in either card order (e.g. "KsJs" or "JsKs")
    let rev_hand = if req.hero_hand.len() == 4 {
        format!("{}{}", &req.hero_hand[2..4], &req.hero_hand[0..2])
    } else {
        String::new()
    };

    let hand_idx = match card_strs
        .iter()
        .position(|s| s == &req.hero_hand || s == &rev_hand)
    {
        Some(idx) => idx,
        None => {
            return SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("Hero hand '{}' not in solver range", req.hero_hand)),
                exploitability: None,
                actions: None,
            };
        }
    };

    let actions = game.available_actions();
    let strategy = game.strategy();
    let n_hands = private_cards.len();

    let mut out = Vec::with_capacity(actions.len());
    for (a_idx, &act) in actions.iter().enumerate() {
        let (kind, amt) = action_to_kind_and_amt(act);
        let prob = strategy[hand_idx + a_idx * n_hands];
        out.push(ActionProb {
            action: kind,
            amount: amt,
            prob,
        });
    }

    SolveResponse {
        ok: true,
        pong: None,
        error: None,
        exploitability: Some(exp),
        actions: Some(out),
    }
}

fn main() {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());

    for line in stdin.lock().lines() {
        let line = match line {
            Ok(l) => l,
            Err(_) => break,
        };
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let resp = match serde_json::from_str::<SolveRequest>(trimmed) {
            Ok(req) => handle_solve(req),
            Err(e) => SolveResponse {
                ok: false,
                pong: None,
                error: Some(format!("JSON parse error: {}", e)),
                exploitability: None,
                actions: None,
            },
        };
        if let Ok(json) = serde_json::to_string(&resp) {
            let _ = writeln!(out, "{}", json);
            let _ = out.flush();
        }
    }
}
