"""Check a CHARGE-SHARE equilibrium certificate against the archived SRML fixtures.

This is a separate analytical check, not a solver run or an extracted solver
witness. Only the Python standard library is required. For two robots of
capacity b, staggered charging achieves 2b/(b+1) for each robot. The potential
Phi(e)=2e/(b+1) proves that no unilateral strategy can exceed this value:
w <= 2b/(b+1) + Phi(e) - Phi(e') for every transition.
"""
import argparse
import ast
import itertools
import json
import re
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def boolean(node, valuation):
    if isinstance(node, ast.Name):
        return valuation[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not boolean(node.operand, valuation)
    if isinstance(node, ast.BoolOp):
        values = [boolean(value, valuation) for value in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        if isinstance(node.op, ast.Or):
            return any(values)
    raise ValueError(f"Unsupported guard syntax: {ast.dump(node)}")


def assignments(text):
    parts = [part.strip() for part in text.rstrip(';').split(',')]
    result = {}
    for part in parts:
        match = re.fullmatch(r"(\w+)'\s*:=\s*(true|false)", part)
        require(match is not None, f"Unexpected assignment: {part}")
        result[match[1]] = match[2] == 'true'
    return result


def level_name(level, capacity):
    if level == 0:
        return 'low'
    if level == capacity:
        return 'full'
    return 'mid' if capacity == 2 else f'mid{level}'


def check_capacity(capacity):
    fixture = ROOT / f'eve-py/src/experiments/final_v1/charge_share_2_{capacity}_nonempty.rml'
    source = fixture.read_text(encoding='utf-8')
    environment = source.split('module environment controls', 1)[1].split('\npayoffs', 1)[0]
    initial, updates = re.split(r'(?m)^\s+update\s*$', environment, maxsplit=1)
    initial_values = assignments(initial.split('~>', 1)[1].strip())
    require(all(initial_values[f'full_{robot}'] for robot in (1, 2)), 'Initial batteries must be full')
    commands = []
    for guard, body in re.findall(r'::\s*(.*?)\s*~>\s*(.*?);', updates):
        commands.append((ast.parse(guard.replace('!', 'not ').strip(), mode='eval').body,
                         assignments(body)))
    rewards = re.findall(r'::\s*\(R([12]),\s*(\w+),\s*(\d+)\);', source.split('\npayoffs', 1)[1])
    require(len(rewards) == 6, 'Expected three reward declarations per robot')
    rho = Fraction(2 * capacity, capacity + 1)

    def step(energy, actions):
        valuation = {'true': True, 'false': False}
        for robot, value in enumerate(energy, 1):
            for level in range(capacity + 1):
                valuation[f'{level_name(level, capacity)}_{robot}'] = value == level
            valuation[f'a_{robot}'] = actions[robot - 1]
        matches = [body for guard, body in commands if boolean(guard, valuation)]
        require(len(matches) == 1, 'Environment commands must be deterministic and complete')
        body = matches[0]
        requesting = [i for i in range(2) if energy[i] == 0 and actions[i]]
        collision = len(requesting) > 1
        next_energy, decoded_rewards = [], []
        for i, robot in enumerate((1, 2)):
            working = energy[i] > 0 and actions[i]
            request = energy[i] == 0 and actions[i]
            charged = request and not collision
            failed = request and collision
            expected_energy = (energy[i] - 1 if working else capacity if charged else energy[i])
            actual_levels = [level for level in range(capacity + 1)
                             if body[f'{level_name(level, capacity)}_{robot}']]
            require(actual_levels == [expected_energy], 'Battery update differs from the reference dynamics')
            for flag, expected in (('work', working), ('request', request), ('charged', charged),
                                   ('reqfail', failed), ('payoff0', not (working or failed))):
                require(body[f'{flag}_{robot}'] == expected, f'Incorrect {flag} event')
            reward = next(int(value) - 1 for owner, proposition, value in rewards
                          if int(owner) == robot and body[proposition])
            require(reward == 2 * working - failed, 'Reward declaration differs from the reference reward')
            require(Fraction(reward) <= rho + Fraction(2 * (energy[i] - expected_energy), capacity + 1),
                    'The payoff upper-bound certificate fails')
            next_energy.append(expected_energy)
            decoded_rewards.append(reward)
        require(body['collision'] == collision, 'Incorrect collision flag')
        return tuple(next_energy), tuple(decoded_rewards), collision

    count = 0
    for energy in itertools.product(range(capacity + 1), repeat=2):
        for actions in itertools.product((False, True), repeat=2):
            step(energy, actions)
            count += 1
    energy, _, _ = step((capacity, capacity), (True, False))
    period_start = energy
    period = []
    for _ in range(capacity + 1):
        previous = energy
        energy, reward, collision = step(energy, (True, True))
        require(not collision, 'The proposed schedule has a charging collision')
        period.append({'energy_before': previous, 'energy_after': energy, 'true_rewards': reward})
    require(energy == period_start, 'The schedule is not periodic')
    payoffs = [sum(Fraction(row['true_rewards'][i]) for row in period) / len(period) for i in range(2)]
    require(payoffs == [rho, rho], 'The proposed schedule does not attain both payoff upper bounds')
    return {'capacity': capacity, 'fixture': str(fixture.relative_to(ROOT)).replace('\\', '/'),
            'checked_transitions': count, 'period_length': len(period),
            'payoff_upper_bound_each': str(rho), 'schedule_payoff_each': str(rho),
            'encoded_payoff_each': str(rho + 1), 'period': period,
            'nonemptiness_analytical_answer': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = {'kind': 'analytical certificate; not a solver witness',
              'reward_units': 'original rewards (the SRML encoding adds 1)',
              'cases': [check_capacity(capacity) for capacity in (2, 3, 4)]}
    text = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
