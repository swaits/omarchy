// The Python runner owns the VMs and the durable measurement archive.
// Ask for one curve at a time. A VM failure must never look like a good score.
use heuropt::prelude::*;
use std::io::{self, Write};

struct Memory;
impl Problem for Memory {
    type Decision = Vec<f64>;

    fn objectives(&self) -> ObjectiveSpace {
        ObjectiveSpace::new(vec![
            Objective::minimize("stall"),
            Objective::minimize("work"),
            Objective::minimize("pressure"),
            Objective::minimize("capacity_loss_pct"),
        ])
    }

    fn evaluate(&self, x: &Vec<f64>) -> Evaluation {
        let curve: Vec<_> = x.iter().map(|n| n.round().to_string()).collect();
        println!("{}", curve.join(" "));
        io::stdout().flush().unwrap();
        let mut line = String::new();
        if io::stdin().read_line(&mut line).unwrap() == 0 {
            std::process::exit(1);
        }
        let scores: Vec<f64> = line
            .split_whitespace()
            .map(|s| s.parse().unwrap())
            .collect();
        assert!(scores.len() == 4 && scores.iter().all(|v| v.is_finite()));
        Evaluation::new(scores)
    }
}

fn main() {
    let generations = std::env::args().nth(1).unwrap().parse().unwrap();
    // Swappiness at 4 and 32 GiB, zram quarter-RAM units, codec, TTL steps,
    // writeback ceiling in 128 MiB units, graphical cap threshold selector.
    let bounds = vec![
        (1., 16.),
        (0., 10.),
        (2., 8.),
        (0., 1.),
        (0., 4.),
        (1., 4.),
        (0., 1.),
    ];
    let mut opt = Nsga2::new(
        Nsga2Config {
            population_size: 6,
            generations,
            seed: 73,
        },
        RealBounds::new(bounds.clone()),
        CompositeVariation {
            crossover: SimulatedBinaryCrossover::new(bounds.clone(), 15., 0.9),
            mutation: PolynomialMutation::new(bounds, 20., 1.0 / 7.0),
        },
    );
    opt.run(&Memory);
}
