import hashlib
import os
import sys
import time
import warnings

import numpy as np

from itertools import product as itertools_product
import subprocess
import json
from typing import Set, List, Tuple, Dict, Any
from scipy.spatial import ConvexHull
from fractions import Fraction
from .QuantitativeKripkeStructure import QuantitativeKripkeStructure
from .flow_lp import extract_supported_fragment, mscc_flow_feasibility

sys.path.insert(0, "../../")
import ply.lex as lex
import ply.yacc as yacc

addrOfZ3Solver = '/home/artifact-user/z3_lp_solver.py'
addrOfSpotLib = '/home/artifact-user/ltl_to_nbw.py'


class UnsupportedQuantitativeSpecificationError(Exception):
    'EVE-MP verification utilities.'















class LTLimProcessor:
    def __init__(self):
        self.tokens = [
            'IDENTIFIER', 'REAL', 'RATIONAL',
            'NEG', 'AND', 'OR', 'IMPLIES', 'IFF',
            'NEXT', 'FINALLY', 'GLOBALLY', 'UNTIL', 'RELEASE',
            'SUM', 'AVG', 'LIM_INF_AVG', 'LIM_SUP_AVG',
            'GEQ', 'LEQ', 'EQ', 'GT', 'LT',
            'PLUS', 'MINUS', 'TIMES', 'DIVIDE',
            'LPAREN', 'RPAREN'
        ]

        self.lexer = lex.lex(module=self)
        self.parser = yacc.yacc(module=self, debug=False)
        self.variables = set()
        self.propositions = set()
        self.limit_avg_assertions = []

    # Lexer (same as before)
    def t_LIM_INF_AVG(self, t):
        r'LimInfAvg'
        return t

    def t_LIM_SUP_AVG(self, t):
        r'LimSupAvg'
        return t

    def t_SUM(self, t):
        r'Sum'
        return t

    def t_AVG(self, t):
        r'Avg'
        return t

    def t_NEXT(self, t):
        r'\bX\b'
        return t

    def t_FINALLY(self, t):
        r'\bF\b'
        return t

    def t_GLOBALLY(self, t):
        r'\bG\b'
        return t

    def t_UNTIL(self, t):
        r'\bU\b'
        return t

    def t_RELEASE(self, t):
        r'\bR\b'
        return t

    def t_NEG(self, t):
        r'¬|!'
        return t

    def t_AND(self, t):
        r'∧|&&|&'
        # Single '&' added alongside '∧'/'&&' for the GR(1) mode's
        # recurrence-body syntax (gr1_checker.py), e.g. "GF (p & !q)" --
        # purely additive (longer alternatives listed first so "&&" still
        # matches as one AND token, not two), so every existing formula
        # using '∧'/'&&' is completely unaffected.
        return t

    def t_OR(self, t):
        r'∨|\|\||\|'
        # Single '|' added alongside '∨'/'||', same rationale as t_AND above.
        return t

    def t_IMPLIES(self, t):
        r'->|=>|→'
        return t

    def t_IFF(self, t):
        r'<->|<=>|↔'
        return t

    def t_GEQ(self, t):
        r'>='
        return t

    def t_LEQ(self, t):
        r'<='
        return t

    def t_EQ(self, t):
        r'='
        return t

    def t_GT(self, t):
        r'>'
        return t

    def t_LT(self, t):
        r'<'
        return t

    def t_PLUS(self, t):
        r'\+'
        return t

    def t_MINUS(self, t):
        r'-'
        return t

    def t_TIMES(self, t):
        r'\*'
        return t

    def t_DIVIDE(self, t):
        r'/'
        return t

    def t_LPAREN(self, t):
        r'\('
        return t

    def t_RPAREN(self, t):
        r'\)'
        return t

    def t_RATIONAL(self, t):
        r'\d+/\d+'
        # Exact p/q threshold literal (LimInfAvg(v) >= 1/2, etc). Defined
        # BEFORE t_REAL below so PLY's function-rule priority (source
        # order, for function-based tokens) tries this first: a bare
        # NUMBER/NUMBER never reaches signed_real via the general
        # arithmetic_expr/term/DIVIDE production instead, but that
        # production is not exercised by anything in this codebase today
        # (only path_assertion's LimInfAvg/LimSupAvg thresholds ever
        # appear in a formula EVE-MP generates) -- see
        # docs/mean_payoff_solver_and_checker.md for the fragment this
        # grammar actually needs to support.
        num, den = t.value.split('/')
        t.value = Fraction(int(num), int(den))
        return t

    def t_REAL(self, t):
        r'\d+\.\d+|\d+'
        # Fraction(str), not float(str)/Fraction(float(str)): a decimal
        # literal like "0.1" has no exact binary float representation,
        # so going through float() first would already have lost
        # exactness before this value ever reaches signed_real. Integer
        # literals stay plain int (unchanged from before) -- signed_real
        # wraps them in Fraction uniformly at the point of use.
        t.value = Fraction(t.value) if '.' in t.value else int(t.value)
        return t

    def t_IDENTIFIER(self, t):
        r'[a-zA-Z][a-zA-Z0-9_]*'
        return t

    def t_error(self, t):
        print(f"Illegal character '{t.value[0]}'")
        t.lexer.skip(1)

    t_ignore = ' \t\n'

    # Precedence rules
    precedence = (
        ('left', 'OR'),
        ('left', 'AND'),
        ('right', 'IMPLIES'),
        ('right', 'IFF'),
        ('right', 'NEG'),
        ('left', 'UNTIL', 'RELEASE'),
        ('left', 'NEXT', 'FINALLY', 'GLOBALLY'),
    )

    def p_formula(self, p):
        """
        formula : atomic_formula
                | LPAREN formula RPAREN
                | NEG formula
                | NEXT formula
                | FINALLY formula
                | GLOBALLY formula
                | formula AND formula
                | formula OR formula
                | formula IMPLIES formula
                | formula IFF formula
                | formula UNTIL formula
                | formula RELEASE formula
        """
        if len(p) == 2:
            p[0] = p[1]
        elif p[1] == '(':
            # Instead of creating a paren node, just return the inner formula
            # This avoids unnecessary parentheses in the tree
            p[0] = p[2]
        elif p[1] in ['¬', '!', 'X', 'F', 'G']:
            # NEG must canonicalise '!' to '¬' the same way the op_map
            # below canonicalises '->'/'=>' to '→': negate_formula()'s
            # double-negation-elimination case only matches op == '\xac',
            # so an uncanonicalised '!' tree silently fails to negate at
            # all (confirmed: '!p' negated to itself, unchanged).
            prefix_op = '¬' if p[1] in ('¬', '!') else p[1]
            p[0] = (prefix_op, p[2])
        else:
            op_map = {
                '->': '→', '=>': '→', '→': '→',
                '<->': '↔', '<=>': '↔', '↔': '↔',
                '∧': '∧', '&&': '∧', '&': '∧',
                '∨': '∨', '||': '∨', '|': '∨',
                'U': 'U', 'R': 'R'
            }
            canonical_op = op_map.get(p[2], p[2])
            p[0] = (canonical_op, p[1], p[3])

    def p_atomic_formula(self, p):
        """
        atomic_formula : proposition
                      | path_assertion
                      | prefix_assertion
        """
        p[0] = p[1]

    def p_proposition(self, p):
        """proposition : IDENTIFIER"""
        self.propositions.add(p[1])
        p[0] = ('prop', p[1])

    def p_path_assertion(self, p):
        """
        path_assertion : LIM_INF_AVG LPAREN IDENTIFIER RPAREN GEQ signed_real
                      | LIM_SUP_AVG LPAREN IDENTIFIER RPAREN GEQ signed_real
                      | LIM_INF_AVG LPAREN IDENTIFIER RPAREN LEQ signed_real
                      | LIM_SUP_AVG LPAREN IDENTIFIER RPAREN LEQ signed_real
                      | LIM_INF_AVG LPAREN IDENTIFIER RPAREN GT signed_real
                      | LIM_SUP_AVG LPAREN IDENTIFIER RPAREN GT signed_real
                      | LIM_INF_AVG LPAREN IDENTIFIER RPAREN LT signed_real
                      | LIM_SUP_AVG LPAREN IDENTIFIER RPAREN LT signed_real
        """
        self.variables.add(p[3])
        assertion = (p[1], p[3], p[5], p[6])  # (type, variable, operator, value)
        self.limit_avg_assertions.append(assertion)
        p[0] = assertion

    def p_signed_real(self, p):
        """
        signed_real : REAL
                    | RATIONAL
                    | MINUS REAL
                    | MINUS RATIONAL
        """
        # Always produce an exact Fraction, regardless of which
        # alternative matched (int REAL, Fraction REAL from a decimal
        # literal, or Fraction RATIONAL from a p/q literal) -- this is
        # the threshold value a path_assertion (LimInfAvg/LimSupAvg)
        # carries all the way through negate_formula/tree_to_string.
        value = p[1] if len(p) == 2 else p[2]
        magnitude = value if isinstance(value, Fraction) else Fraction(value)
        p[0] = magnitude if len(p) == 2 else -magnitude

    def p_prefix_assertion(self, p):
        """
        prefix_assertion : arithmetic_expr GEQ arithmetic_expr
                        | arithmetic_expr LEQ arithmetic_expr
                        | arithmetic_expr GT arithmetic_expr
                        | arithmetic_expr LT arithmetic_expr
                        | arithmetic_expr EQ arithmetic_expr
        """
        p[0] = ('assert', p[1], p[2], p[3])

    def p_arithmetic_expr(self, p):
        """
        arithmetic_expr : term
                       | arithmetic_expr PLUS term
                       | arithmetic_expr MINUS term
        """
        if len(p) == 2:
            p[0] = p[1]
        else:
            p[0] = (p[2], p[1], p[3])

    def p_term(self, p):
        """
        term : factor
             | term TIMES factor
             | term DIVIDE factor
        """
        if len(p) == 2:
            p[0] = p[1]
        else:
            p[0] = (p[2], p[1], p[3])

    def p_factor(self, p):
        """
        factor : REAL
               | variable
               | sum_expr
               | avg_expr
               | LPAREN arithmetic_expr RPAREN
        """
        if len(p) == 2:
            p[0] = p[1]
        else:
            p[0] = p[2]

    def p_variable(self, p):
        """variable : IDENTIFIER"""
        self.variables.add(p[1])
        p[0] = ('var', p[1])

    def p_sum_expr(self, p):
        """sum_expr : SUM LPAREN IDENTIFIER RPAREN"""
        self.variables.add(p[3])
        p[0] = ('Sum', p[3])

    def p_avg_expr(self, p):
        """avg_expr : AVG LPAREN IDENTIFIER RPAREN"""
        self.variables.add(p[3])
        p[0] = ('Avg', p[3])

    def p_error(self, p):
        if p:
            raise SyntaxError(f"Syntax error at '{p.value}'")
        else:
            raise SyntaxError("Syntax error at EOF")

    def parse(self, formula):
        """Parse formula and return parse tree"""
        self.variables.clear()
        self.propositions.clear()
        self.limit_avg_assertions.clear()
        return self.parser.parse(formula, lexer=self.lexer)

    def negate_formula(self, tree):
        """Step 1: Negate the parse tree to get ϕ = ¬ψ - FIXED VERSION"""
        if tree is None:
            return None

        if isinstance(tree, tuple):
            op = tree[0]

            if op in ['prop', 'var', 'real', 'Sum', 'Avg']:
                return ('¬', tree)

            elif op in ['LimInfAvg', 'LimSupAvg']:
                # Negate path assertion: ¬(LimXAvg(v) ≥ c) ≡ LimXAvg(v) < c
                # But we need to return the same structure as the parser expects
                old_op = tree[2]  # This is the comparison operator token
                neg_ops = {'>=': '<', '<=': '>', '>': '<=', '<': '>=', '=': '!='}
                new_op = neg_ops.get(old_op, f'¬{old_op}')

                # Return in the same format: (type, variable, operator, value)
                return (tree[0], tree[1], new_op, tree[3])

            elif op == 'assert':
                # Negate comparison operators
                old_op = tree[2]
                neg_ops = {'>=': '<', '<=': '>', '>': '<=', '<': '>=', '=': '!='}
                new_op = neg_ops.get(old_op, f'¬{old_op}')
                return ('assert', tree[1], new_op, tree[3])

            elif op == '¬':
                return tree[1]  # Double negation

            elif op == 'X':
                return 'X', self.negate_formula(tree[1])

            elif op == 'F':
                return 'G', self.negate_formula(tree[1])

            elif op == 'G':
                return 'F', self.negate_formula(tree[1])

            elif op == '∧':
                return '∨', self.negate_formula(tree[1]), self.negate_formula(tree[2])

            elif op == '∨':
                return '∧', self.negate_formula(tree[1]), self.negate_formula(tree[2])

            elif op == '→':
                # ¬(φ → ψ) ≡ φ ∧ ¬ψ
                return '∧', tree[1], self.negate_formula(tree[2])

            elif op == '↔':
                # ¬(φ ↔ ψ) ≡ (φ ∧ ¬ψ) ∨ (¬φ ∧ ψ)
                return ('∨',
                        ('∧', tree[1], self.negate_formula(tree[2])),
                        ('∧', self.negate_formula(tree[1]), tree[2]))

            elif op == 'U':
                return 'R', self.negate_formula(tree[1]), self.negate_formula(tree[2])

            elif op == 'R':
                return 'U', self.negate_formula(tree[1]), self.negate_formula(tree[2])

            elif op == 'paren':
                return 'paren', self.negate_formula(tree[1])

            else:  # Arithmetic operators
                return tree

        return tree

    def tree_to_string(self, tree):
        """Convert parse tree to string - always safe parentheses - FIXED"""
        if tree is None:
            return ""

        # Handle truth values
        if tree in ['T', 'true']:
            return "true"
        elif tree in ['F', 'false']:
            return "false"

        if isinstance(tree, tuple):
            op = tree[0]

            if op == 'prop':
                return tree[1]
            elif op == 'var':
                return tree[1]
            elif op == 'real':
                return str(tree[1])
            elif op in ['LimInfAvg', 'LimSupAvg']:
                # FIX: Handle the negated operators properly
                operator = tree[2]
                # Convert internal representation back to proper syntax
                if operator == '<=':
                    operator = '<='
                elif operator == '>=':
                    operator = '>='
                elif operator == '<':
                    operator = '<'
                elif operator == '>':
                    operator = '>'
                elif operator == '=':
                    operator = '='
                return f"{op}({tree[1]}) {operator} {tree[3]}"
            elif op == 'assert':
                return f"{self.tree_to_string(tree[1])} {tree[2]} {self.tree_to_string(tree[3])}"
            elif op in ['Sum', 'Avg']:
                return f"{op}({tree[1]})"
            elif op in ['¬', 'X', 'F', 'G']:
                inner = self.tree_to_string(tree[1])
                return f"{op}({inner})"
            elif op in ['∧', '∨', '→', '↔', 'U', 'R']:
                left = self.tree_to_string(tree[1])
                right = self.tree_to_string(tree[2])
                return f"({left} {op} {right})"
            elif op == 'paren':
                inner = self.tree_to_string(tree[1])
                return f"({inner})"
            else:
                parts = [self.tree_to_string(child) for child in tree[1:]]
                return f"({op} {' '.join(parts)})"

        else:
            return str(tree)

    def _needs_parentheses(self, expression):
        """Determine if an expression needs parentheses"""
        # Never put parentheses around truth values
        if expression in ['true', 'false']:
            return False

        # Never put parentheses around simple propositions
        if expression.isalpha() and expression not in ['true', 'false']:
            return False

        # Put parentheses around binary operations
        if any(op in expression for op in [' ∧ ', ' ∨ ', ' → ', ' ↔ ', ' U ', ' R ']):
            return True

        # Put parentheses around expressions with spaces (complex expressions)
        if ' ' in expression:
            return True

        return False


    def _needs_parentheses_for_binary(self, expression, parent_op):
        """Check if a binary expression needs parentheses given the parent operator"""
        if expression in ['true', 'false']:
            return False

        # If it's a simple atom, no parentheses needed
        if not any(char in expression for char in [' ', '∧', '∨', '→', '↔', 'U', 'R']):
            return False

        # Operator precedence rules
        precedence = {
            'U': 1, 'R': 1,
            '→': 2, '↔': 2,
            '∧': 3, '∨': 3
        }

        # Extract the main operator from the expression if it's binary
        main_op = None
        if expression.startswith('(') and expression.endswith(')'):
            inner = expression[1:-1]
            # Try to find the main operator
            for op in [' U ', ' R ', ' → ', ' ↔ ', ' ∧ ', ' ∨ ']:
                if op in inner:
                    main_op = op.strip()
                    break

        if main_op and main_op in precedence and parent_op in precedence:
            return precedence[main_op] < precedence[parent_op]

        return True


    def extract_limit_avg_assertions(self, tree):
        """Extract all limit-average assertions from the parse tree"""
        assertions = []

        def traverse(node):
            if isinstance(node, tuple):
                if node[0] in ['LimInfAvg', 'LimSupAvg']:
                    assertions.append(node)
                else:
                    for child in node[1:]:
                        if isinstance(child, tuple) or isinstance(child, (int, float, str)):
                            traverse(child)

        traverse(tree)
        return assertions


    def build_boolean_combination(self, assertions, truth_values):
        """Build the Boolean combination of limit-average assertions"""
        if not assertions:
            return "T"  # No assertions, always true

        terms = []
        for i, (assertion, truth_value) in enumerate(zip(assertions, truth_values)):
            assertion_str = self.tree_to_string(assertion)
            if truth_value:
                terms.append(assertion_str)
            else:
                terms.append(f"¬{assertion_str}")

        if len(terms) == 1:
            return terms[0]
        else:
            return " ∧ ".join(f"({term})" for term in terms)

    def process_formula_negation(self, formula_psi):
        """Complete pipeline: Given formula ψ, process ¬ψ and detach limit-average assertions"""

        print("=" * 80)
        print(f"PROCESSING FORMULA ψ: {formula_psi}")
        print("=" * 80)

        # Step 1: Parse the original formula ψ
        print("Step 1: Parsing original formula ψ")
        tree_psi = self.parse(formula_psi)
        if tree_psi is None:
            raise ValueError("Failed to parse formula ψ")

        parsed_psi = self.tree_to_string(tree_psi)
        print(f"Parsed ψ: {parsed_psi}")

        # Step 2: Negate to get ϕ = ¬ψ
        print("\nStep 2: Negating formula to get ϕ = ¬ψ")
        tree_phi = self.negate_formula(tree_psi)
        formula_phi = self.tree_to_string(tree_phi)
        print(f"Negated formula ϕ: {formula_phi}")

        # Step 3: Extract limit-average assertions from ϕ
        assertions = self.extract_limit_avg_assertions(tree_phi)
        print(f"\nStep 3: Found {len(assertions)} limit-average assertions in ϕ:")
        for i, assertion in enumerate(assertions):
            print(f"  θ{i + 1}: {self.tree_to_string(assertion)}")

        if not assertions:
            print("No limit-average assertions found in ϕ. Formula is already standard LTL.")
            # Return both disjuncts AND the negated formula
            return [("true", formula_phi)], formula_phi  # Single disjunct with no limit-average part

        # Step 4: Generate all possible truth assignments (2^n combinations)
        n = len(assertions)
        truth_assignments_list = list(itertools_product([True, False], repeat=n))
        print(f"\nStep 4: Generating {len(truth_assignments_list)} truth assignments")

        # Step 5: Build the disjunction for ϕ
        disjuncts = []
        print("Step 5: Building disjuncts for ϕ:")

        for truth_values in truth_assignments_list:
            # Build the LTL formula with assertions replaced by truth values
            ltl_formula_tree = self.replace_assertions_with_truth_values(tree_phi,
                                                                         list(zip(assertions, truth_values)))
            ltl_formula = self.tree_to_string(ltl_formula_tree)

            # Build the Boolean combination of limit-average assertions
            limit_avg_formula = self.build_boolean_combination(assertions, truth_values)

            disjunct = (limit_avg_formula, ltl_formula)
            disjuncts.append(disjunct)

            print(f"  Disjunct: {limit_avg_formula} ∧ {ltl_formula}")

        # Step 6: Return the final disjunction
        print(f"\nStep 6: Final disjunction has {len(disjuncts)} disjuncts")
        return disjuncts, formula_phi  # Always return both values

    def complete_pipeline_with_nbw(self, formula_psi):
        """Complete pipeline with NBW conversion - DEBUG VERSION"""
        print("COMPLETE PIPELINE WITH NBW CONVERSION")
        print("=" * 80)

        # Steps 1-6: Process formula and detach limit-average assertions
        try:
            print("DEBUG: Calling process_formula_negation...")
            disjuncts, negated_formula = self.process_formula_negation(formula_psi)
            print(f"DEBUG: Got {len(disjuncts)} disjuncts")

        except ValueError as e:
            print(f"Error in processing formula: {e}")
            return None

        if not disjuncts:
            print("No disjuncts generated")
            return None

        print("\n" + "=" * 80)
        print("NBW CONVERSION STEP")
        print("=" * 80)

        # Convert each LTL formula ξ to NBW using WSL Spot
        nbw_results = []
        for i, (chi, xi) in enumerate(disjuncts):
            print(f"\n--- Disjunct {i + 1} ---")
            print(f"χ (limit-average): {chi}")
            print(f"ξ (LTL): {xi}")

            # Convert LTL to NBW
            print(f"DEBUG: Converting LTL to NBW for: {xi}")
            result = self.wsl_converter.ltl_to_nbw(xi)
            nbw_results.append((chi, xi, result))

            self.wsl_converter.print_automaton_details(result, xi)

        print(f"DEBUG: Returning {len(nbw_results)} NBW results")
        return nbw_results

    def replace_assertions_with_truth_values(self, tree, truth_assignments):
        """Replace limit-average assertions with truth values based on assignments WITH SIMPLIFICATION"""
        if not isinstance(tree, tuple):
            # Convert old format to new format
            if tree == 'T':
                return 'true'
            elif tree == 'F':
                return 'false'
            return tree

        op = tree[0]

        # If this is a limit-average assertion, replace with truth value
        if op in ['LimInfAvg', 'LimSupAvg']:
            for assertion, truth_value in truth_assignments:
                if tree == assertion:
                    return 'true' if truth_value else 'false'
            return tree  # Should not happen

        # Recursively process children FIRST
        new_children = []
        for child in tree[1:]:
            if isinstance(child, tuple):
                new_child = self.replace_assertions_with_truth_values(child, truth_assignments)
                new_children.append(new_child)
            elif child == 'T':
                new_children.append('true')
            elif child == 'F':
                new_children.append('false')
            else:
                new_children.append(child)

        # Simplify Boolean expressions after replacement
        simplified_tree = (op,) + tuple(new_children)
        return self.simplify_boolean_expression(simplified_tree)

    def simplify_boolean_expression(self, tree):
        """Simplify Boolean expressions after truth value substitution"""
        if not isinstance(tree, tuple):
            return tree

        op = tree[0]

        # Handle unary operators
        if op == '¬':
            child = tree[1]
            if child == 'true':
                return 'false'
            elif child == 'false':
                return 'true'
            elif isinstance(child, tuple) and child[0] == '¬':
                return self.simplify_boolean_expression(child[1])  # Double negation
            return tree

        # Handle binary operators
        if op in ['∧', '∨', '→', '↔']:
            left = tree[1]
            right = tree[2]

            # Simplify children first
            left_simple = self.simplify_boolean_expression(left) if isinstance(left, tuple) else left
            right_simple = self.simplify_boolean_expression(right) if isinstance(right, tuple) else right

            # Boolean simplification rules
            if op == '∧':
                # true ∧ φ ≡ φ
                if left_simple == 'true':
                    return right_simple
                # φ ∧ true ≡ φ
                if right_simple == 'true':
                    return left_simple
                # false ∧ φ ≡ false
                if left_simple == 'false' or right_simple == 'false':
                    return 'false'

            elif op == '∨':
                # true ∨ φ ≡ true
                if left_simple == 'true' or right_simple == 'true':
                    return 'true'
                # false ∨ φ ≡ φ
                if left_simple == 'false':
                    return right_simple
                # φ ∨ false ≡ φ
                if right_simple == 'false':
                    return left_simple

            elif op == '→':
                # true → φ ≡ φ
                if left_simple == 'true':
                    return right_simple
                # false → φ ≡ true
                if left_simple == 'false':
                    return 'true'
                # φ → true ≡ true
                if right_simple == 'true':
                    return 'true'
                # φ → false ≡ ¬φ
                if right_simple == 'false':
                    return ('¬', left_simple) if not isinstance(left_simple, str) or left_simple not in ['true',
                                                                                                         'false'] else 'true'

            elif op == '↔':
                # true ↔ φ ≡ φ
                if left_simple == 'true':
                    return right_simple
                # φ ↔ true ≡ φ
                if right_simple == 'true':
                    return left_simple
                # false ↔ φ ≡ ¬φ
                if left_simple == 'false':
                    return ('¬', right_simple) if not isinstance(right_simple, str) or right_simple not in ['true',
                                                                                                            'false'] else 'true'
                # φ ↔ false ≡ ¬φ
                if right_simple == 'false':
                    return ('¬', left_simple) if not isinstance(left_simple, str) or left_simple not in ['true',
                                                                                                         'false'] else 'true'

            # If no simplification applied, return the simplified children
            if left_simple != left or right_simple != right:
                return (op, left_simple, right_simple)

        # For temporal operators, just simplify children but keep structure
        if op in ['X', 'F', 'G', 'U', 'R']:
            simplified_children = [self.simplify_boolean_expression(child) if isinstance(child, tuple) else child
                                   for child in tree[1:]]
            return (op,) + tuple(simplified_children)

        return tree


# Defined here, after LTLimProcessor, so the grammar rules' line numbers
# (recorded in core/parsetab.py) do not move.
class CheckerOperationalError(RuntimeError):
    """The checker could not finish its own pipeline for a disjunct, so it
    has no verdict. This is never SAT or UNSAT: a disjunct that was never
    checked must not count as 'no fair computation'."""


class LTLTranslationError(CheckerOperationalError):
    """LTL -> NBW translation (WSLSpotConverter.ltl_to_nbw) reported failure."""


class ProductConstructionError(CheckerOperationalError):
    """Building the product K x A_xi raised."""


class WSLSpotConverter:
    "LTL -> NBW conversion via a local Spot install (spot_nbw.py).\n\n    Originally shelled out to `wsl python3 /home/artifact-user/ltl_to_nbw.py`,\n    a script on the original author's Windows/WSL machine that isn't\n    present in this environment. Kept the class name/constructor/method\n    signature so every existing call site (WSLSpotLTLimProcessor,\n    EnhancedLTLimProcessor) needs no changes -- only the backend moved."







    def __init__(self, wsl_script_path=addrOfSpotLib):
        self.wsl_script_path = wsl_script_path
        self._test_spot_available()

    def _test_spot_available(self):
        """Check the local Spot bindings import correctly."""
        try:
            import spot
            print(f"✓ Spot {spot.version()} available (local backend, no WSL)")
        except Exception as e:
            print(f"✗ Spot import failed: {e}")

    def ltl_to_nbw(self, ltl_formula):
        """Convert ltl_formula to an NBW using the local Spot backend."""
        from .spot_nbw import ltl_to_nbw_spot
        try:
            return ltl_to_nbw_spot(ltl_formula)
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def print_automaton_details(self, result, formula):
        """Print automaton details"""
        if not result.get('success', False):
            print(f"Failed to convert: {formula}")
            print(f"   Error: {result.get('error', 'Unknown error')}")
            return

        print(f"\n{'=' * 60}")
        print(f"LTL Formula: {formula}")
        if 'formula_used' in result:
            print(f"   (Converted to: {result['formula_used']})")
        print(f"{'=' * 60}")
        print(f"States: {result['states']}")
        print(f"Edges: {result['edges']}")
        print(f"Acceptance: {result['acceptance']}")
        print(f"Deterministic: {result['is_deterministic']}")

        # Save HOA to file
        if 'hoa_format' in result:
            safe_name = formula.replace(' ', '_').replace('&', 'and').replace('|', 'or')
            filename = f"automaton_{safe_name}.hoa"
            # Filesystems cap a single name at NAME_MAX *bytes* (255 on
            # ext4), and non-ASCII operators in the formula (e.g. the
            # U+2227/U+2192 spot prints) take 3 bytes each -- so measure the
            # encoded length, not len(). Long formulas fall back to a short
            # deterministic name derived from the formula.
            try:
                name_max = os.pathconf('.', 'PC_NAME_MAX')
            except (AttributeError, OSError, ValueError):
                name_max = 255
            if len(os.fsencode(filename)) > name_max:
                digest = hashlib.sha256(formula.encode('utf-8')).hexdigest()[:32]
                filename = f"automaton_{digest}.hoa"
            with open(filename, 'w', encoding='utf-8') as f:
                f.write(result['hoa_format'])
            print(f"HOA format saved to: {filename}")


class WSLZ3Solver:
    """LP feasibility check via scipy.optimize.linprog (local_lp.py).

    Originally shelled out to a Z3 script over WSL, at a hardcoded path on
    the original author's Windows machine that isn't present here. Kept
    the class name/constructor/method signature so _check_fair_computations()
    needs no changes -- only the backend moved. The problem itself (does the
    convex hull of these cycle vectors intersect the chi region?) is a
    linear feasibility problem, not something that actually needs an SMT
    solver -- see local_lp.py."""

    def __init__(self, wsl_script_path=addrOfZ3Solver):
        self.wsl_script_path = wsl_script_path
        self._test_scipy_available()

    def _test_scipy_available(self):
        try:
            import scipy.optimize
            print("Local LP backend available (scipy.optimize.linprog, no WSL/Z3)")
        except Exception as e:
            print(f"scipy import failed: {e}")

    def check_feasibility(self, cycle_vectors, variables, limit_avg_formula):
        """Solve the convex-hull/chi feasibility LP locally."""
        from .local_lp import check_feasibility as local_check_feasibility
        try:
            return local_check_feasibility(cycle_vectors, variables, limit_avg_formula)
        except Exception as e:
            return {'success': False, 'error': str(e)}



class WSLSpotLTLimProcessor(LTLimProcessor):
    """Enhanced processor using WSL Spot for NBW conversion"""

    def __init__(self, wsl_script_path=addrOfSpotLib):
        super().__init__()
        self.wsl_converter = WSLSpotConverter(wsl_script_path)

    def complete_pipeline_with_nbw(self, formula_psi, metrics=None):
        """Complete pipeline with NBW conversion.

        `metrics`, if given a dict, is updated in place with 'parse_time'
        (process_formula_negation: parse + negate + detach limit-average
        assertions), 'spot_translation_time' (sum over disjuncts),
        'nbw_states', 'nbw_edges' (sum over disjuncts' successful
        translations) -- purely additive instrumentation for
        benchmarking; default None leaves behavior identical to before
        this parameter existed."""
        print("COMPLETE PIPELINE WITH NBW CONVERSION")
        print("=" * 80)

        # Your existing steps 1-6
        t0 = time.perf_counter() if metrics is not None else None
        disjuncts, negated_formula = self.process_formula_negation(formula_psi)
        if metrics is not None:
            metrics['parse_time'] = metrics.get('parse_time', 0.0) + (time.perf_counter() - t0)

        if not disjuncts:
            return

        print("\n" + "=" * 80)
        print("NBW CONVERSION STEP")
        print("=" * 80)

        nbw_results = []
        for i, (chi, xi) in enumerate(disjuncts):
            print(f"\n--- Disjunct {i + 1} ---")
            print(f"χ (limit-average): {chi}")
            print(f"ξ (LTL): {xi}")

            # Convert LTL to NBW
            result = self.wsl_converter.ltl_to_nbw(xi)
            nbw_results.append((chi, xi, result))

            if metrics is not None:
                metrics['spot_translation_time'] = metrics.get('spot_translation_time', 0.0) + result.get(
                    'translation_time', 0.0)
                if result.get('success'):
                    metrics['nbw_states'] = metrics.get('nbw_states', 0) + result.get('states', 0)
                    metrics['nbw_edges'] = metrics.get('nbw_edges', 0) + result.get('edges', 0)

            self.wsl_converter.print_automaton_details(result, xi)

        return nbw_results


# =============================================================================
# PRODUCT CONSTRUCTION CLASSES - ADD THESE TO YOUR EXISTING FILE
# =============================================================================

class NBWState:
    """Represents a state in the NBW"""

    def __init__(self, name, labels=None, is_initial=False, is_accepting=False):
        self.name = name
        self.labels = labels if labels else set()
        self.is_initial = is_initial
        self.is_accepting = is_accepting

    def __repr__(self):
        return f"NBWState({self.name}, initial={self.is_initial}, accepting={self.is_accepting})"

    def __hash__(self):
        return hash(self.name)

    def __eq__(self, other):
        return isinstance(other, NBWState) and self.name == other.name


class NBW:
    """Nondeterministic Büchi Automaton"""

    def __init__(self, hoa_string=None):
        self.states = set()
        self.initial_states = set()
        self.transitions = {}  # dict: (state, symbol) -> set of next states
        self.accepting_states = set()

        if hoa_string:
            self._from_hoa(hoa_string)

    def _from_hoa(self, hoa_string):
        """Initialize from HOA format string"""
        lines = hoa_string.strip().split('\n')

        states_dict = {}
        current_state = None
        aps = []  # Atomic propositions

        for line in lines:
            line = line.strip()
            if not line or line.startswith('--'):
                continue

            if line.startswith('States:'):
                num_states = int(line.split(':')[1].strip())
                for i in range(num_states):
                    state_name = f"b{i}"
                    states_dict[state_name] = NBWState(state_name)
                self.states = set(states_dict.values())

            elif line.startswith('Start:'):
                init_id = line.split(':')[1].strip()
                state_name = f"b{init_id}"
                if state_name in states_dict:
                    states_dict[state_name].is_initial = True
                    self.initial_states.add(states_dict[state_name])

            elif line.startswith('AP:'):
                # Parse atomic propositions: AP: 2 "p" "q"
                parts = line.split()
                num_aps = int(parts[1])
                aps = [ap.strip('"') for ap in parts[2:2 + num_aps]]

            elif line.startswith('Acceptance:'):
                # We assume Büchi acceptance
                pass

            elif line.startswith('State:'):
                parts = line.split()
                state_id = parts[1]
                state_name = f"b{state_id}"
                current_state = states_dict.get(state_name, NBWState(state_name))

                # Check if accepting
                if '{' in line and '}' in line:
                    acc_part = line[line.find('{'):line.find('}') + 1]
                    if '0' in acc_part:  # Büchi acceptance condition
                        current_state.is_accepting = True
                        self.accepting_states.add(current_state)

            elif line.startswith('[') and ']' in line:
                if current_state is None:
                    continue

                # Parse label and target
                label_part, target_part = line.split(']')
                label_str = label_part[1:].strip()
                target_id = target_part.strip()
                target_state = states_dict.get(f"b{target_id}", NBWState(f"b{target_id}"))

                # Convert label to (required-true, required-false) propositions
                symbol = self._parse_hoa_label(label_str, aps)

                # Add transition
                key = (current_state, symbol)
                if key not in self.transitions:
                    self.transitions[key] = set()
                self.transitions[key].add(target_state)

                # Ensure target state is in states
                self.states.add(target_state)

    def _parse_hoa_label(self, label_str, aps):
        """Parse a positional label string into (pos, neg) proposition sets.
        Position i corresponds to aps[i]: '1' = required true, '0' = required
        false, anything else (e.g. '-') = don't-care. 't' = unconstrained.
        ('0' must be tracked, not just ignored: a transition guarded by !p
        is only sound to take when p is actually false, not merely
        "p unmentioned" -- collapsing '0' and don't-care together makes
        negated-literal guards over-match.)"""
        if label_str == 't':  # true - all propositions can be anything
            return (frozenset(), frozenset())
        pos, neg = set(), set()
        for i, char in enumerate(label_str):
            if i >= len(aps):
                break
            if char == '1':
                pos.add(aps[i])
            elif char == '0':
                neg.add(aps[i])
        return (frozenset(pos), frozenset(neg))

    def add_state(self, state):
        self.states.add(state)
        if state.is_initial:
            self.initial_states.add(state)
        if state.is_accepting:
            self.accepting_states.add(state)

    def __repr__(self):
        return f"NBW(states={len(self.states)}, initial={len(self.initial_states)}, accepting={len(self.accepting_states)})"


class ProductAutomaton:
    """Product K × Aξ = (∅, V, S×Q, (sin,qin), R, L, S×α) as defined in the paper"""

    def __init__(self, qks: QuantitativeKripkeStructure, buchi_automaton: NBW, propositions: Set[str]):
        self.qks = qks
        self.buchi = buchi_automaton
        self.propositions = propositions  # Set P from the definition
        self.states = set()  # S × Q
        self.initial_states = set()  # (sin, qin)
        self.transitions = {}  # R: (s,q) -> set of (s',q')
        self.accepting_states = set()  # S × α
        self.variables = qks.V  # V from QKS

        self._build_product()

    def _build_product(self):
        """Build the product automaton K × Aξ according to the formal definition"""
        print("Building product automaton K × Aξ according to formal definition...")

        # Create product states: S × Q
        for k_state in self.qks.states:
            for b_state in self.buchi.states:
                product_state = (k_state, b_state)
                self.states.add(product_state)

                # Check if this is an initial state: (sin, qin)
                if (k_state == self.qks.init_state and
                        b_state in self.buchi.initial_states):
                    self.initial_states.add(product_state)

                # Check if this is an accepting state: S × α
                if b_state.is_accepting:
                    self.accepting_states.add(product_state)

        # Build transitions R according to: R(s,q, s',q') iff R(s,s') and q' ∈ δ(q, [[P]]s)
        for (k_state, b_state) in self.states:
            # Get the Boolean valuation for state s: [[P]]s
            bool_valuation = self.qks.get_boolean_valuation(k_state)

            # Extract the set of true propositions in state s: {p ∈ P | [[p]]s = true}
            true_propositions = {prop for prop in self.propositions if bool_valuation.get(prop, False)}

            # Find all valid buchi transitions: q' ∈ δ(q, [[P]]s)
            valid_b_transitions = []
            for (from_b, symbol), to_states in self.buchi.transitions.items():
                if from_b == b_state:
                    # symbol is (required-true, required-false); a transition
                    # is only valid if both constraints hold in this state
                    pos, neg = symbol
                    if pos.issubset(true_propositions) and neg.isdisjoint(true_propositions):
                        valid_b_transitions.extend(to_states)

            # For each Kripke transition R(s, s'), combine with valid buchi transitions
            for (src, dst) in self.qks.edges:
                if src == k_state:  # This is R(s, s')
                    for b_next in valid_b_transitions:
                        product_next = (dst, b_next)
                        key = (k_state, b_state)
                        if key not in self.transitions:
                            self.transitions[key] = set()
                        self.transitions[key].add(product_next)

        print(f"Product built according to formal definition:")
        print(f"  States (S×Q): {len(self.states)}")
        print(f"  Initial states: {len(self.initial_states)}")
        # for boo in range(len(self.initial_states)):
        print(self.initial_states)
        print(f"  Accepting states (S×α): {len(self.accepting_states)}")
        print(f"  Transitions: {sum(len(t) for t in self.transitions.values())}")

    def get_numeric_valuation(self, product_state):
        """Get numeric valuation: [[v]]_(s,q) = [[v]]_s for every v ∈ V"""
        qks_state, _ = product_state
        return self.qks.get_numeric_valuation(qks_state)

    def get_boolean_valuation(self, product_state):
        """Get boolean valuation for the product state"""
        qks_state, _ = product_state
        return self.qks.get_boolean_valuation(qks_state)

    def __repr__(self):
        return f"ProductAutomaton(S×Q: {len(self.states)}, initial: {len(self.initial_states)}, S×α: {len(self.accepting_states)})"

    def find_msccs(self) -> List[Set[Any]]:
        """Find all Maximal Strongly Connected Components using Tarjan's algorithm"""
        index = 0
        indices = {}
        lowlinks = {}
        stack = []
        on_stack = set()
        msccs = []

        def strongconnect(state):
            nonlocal index
            indices[state] = index
            lowlinks[state] = index
            index += 1
            stack.append(state)
            on_stack.add(state)

            # Consider successors of state
            if state in self.transitions:
                for successor in self.transitions[state]:
                    if successor not in indices:
                        # Successor has not yet been visited; recurse on it
                        strongconnect(successor)
                        lowlinks[state] = min(lowlinks[state], lowlinks[successor])
                    elif successor in on_stack:
                        # Successor is in stack and hence in current SCC
                        lowlinks[state] = min(lowlinks[state], indices[successor])

            # If state is a root node, pop the stack and generate an SCC
            if lowlinks[state] == indices[state]:
                scc = set()
                while True:
                    successor = stack.pop()
                    on_stack.remove(successor)
                    scc.add(successor)
                    if successor == state:
                        break
                msccs.append(scc)

        # Start from all reachable states from initial states
        visited = set()

        def dfs(state):
            if state in visited:
                return
            visited.add(state)
            if state not in indices:
                strongconnect(state)
            if state in self.transitions:
                for successor in self.transitions[state]:
                    dfs(successor)

        # Start DFS from all initial states to find reachable MSCCs
        for init_state in self.initial_states:
            dfs(init_state)

        return msccs

    def check_fairness(self, mscc: Set[Any]) -> bool:
        """Check if MSCC contains accepting states: M ∩ α ≠ ∅"""
        return any(state in self.accepting_states for state in mscc)

    def get_reachable_fair_msccs(self) -> List[Set[Any]]:
        """Get all reachable MSCCs that are fair (M ∩ α ≠ ∅)"""
        all_msccs = self.find_msccs()
        fair_msccs = [mscc for mscc in all_msccs if self.check_fairness(mscc)]
        return fair_msccs

    def print_mscc_analysis(self):
        """Print detailed analysis of MSCCs"""
        print("\n" + "=" * 60)
        print("MSCC ANALYSIS")
        print("=" * 60)

        all_msccs = self.find_msccs()
        fair_msccs = self.get_reachable_fair_msccs()

        print(f"Total MSCCs found: {len(all_msccs)}")
        print(f"Fair MSCCs (M ∩ α ≠ ∅): {len(fair_msccs)}")

        for i, mscc in enumerate(all_msccs):
            is_fair = self.check_fairness(mscc)
            status = "-FAIR" if is_fair else "-NOT FAIR"
            print(f"\nMSCC {i + 1}: {status}")
            print(f"  Size: {len(mscc)} states")

            # Show first few states
            states_list = list(mscc)
            state_preview = states_list[:3]  # Show first 3 states
            preview_str = ", ".join(str(s) for s in state_preview)
            if len(mscc) > 3:
                preview_str += f", ... (+{len(mscc) - 3} more)"
            print(f"  States: [{preview_str}]")

            if is_fair:
                accepting_states = mscc & self.accepting_states
                print(f"  Accepting states in MSCC: {len(accepting_states)}")

    def find_simple_cycles_in_mscc(self, mscc: Set[Any]) -> List[List[Any]]:
        """Find all simple cycles within an MSCC - FIXED with deduplication"""
        cycles = []
        visited = set()

        def dfs(path, current):
            # `path` (not `len(path) > 1`): a length-1 path revisiting its own
            # start via a self-loop *is* a valid (minimal) simple cycle. The
            # old `> 1` guard skipped exactly that case -- a singleton SCC
            # with a self-loop was found as a fair MSCC upstream but then
            # silently reported "0 simple cycles" here, because by the time
            # the self-loop's target (== the start node) was visited, `path`
            # only had 1 element. Ordinary cycles of length >= 2 are
            # unaffected: they still only close once `current` revisits
            # `path[0]`, however long `path` has grown by then.
            if path and current == path[0]:
                # Found a cycle - normalize and check if unique
                normalized_cycle = self._normalize_cycle(path.copy())
                if normalized_cycle not in cycles:
                    cycles.append(normalized_cycle)
                return

            if current in visited:
                return

            visited.add(current)
            path.append(current)

            if current in self.transitions:
                for neighbor in self.transitions[current]:
                    if neighbor in mscc:
                        dfs(path, neighbor)

            path.pop()
            visited.remove(current)

        for start_node in mscc:
            dfs([], start_node)

        return cycles

    def _normalize_cycle(self, cycle: List[Any]) -> List[Any]:
        """Normalize cycle by rotating to smallest element"""
        if not cycle:
            return cycle

        # Find index of smallest element (by string representation)
        min_index = min(range(len(cycle)), key=lambda i: str(cycle[i]))
        return cycle[min_index:] + cycle[:min_index]

    def compute_cycle_values(self, cycle: List[Any]) -> Dict[str, float]:
        """Compute the average value of each variable along a cycle - FIXED with rational precision"""
        if not cycle:
            return {}

        # Use fractions for exact arithmetic to avoid floating-point issues
        sums = {var: Fraction(0) for var in self.variables}
        count = len(cycle)

        for state in cycle:
            kripke_state, _ = state
            numeric_vals = self.qks.get_numeric_valuation(kripke_state)
            for var in self.variables:
                sums[var] += Fraction(str(numeric_vals.get(var, 0.0)))  # Convert to exact fraction

        # Compute exact averages, then convert to float for compatibility
        averages = {var: float(sums[var] / count) for var in self.variables}
        return averages

    def deduplicate_cycle_vectors(self, cycle_values: List[Dict[str, float]], tolerance: float = 1e-9) -> List[
        Dict[str, float]]:
        """Remove duplicate cycle vectors within tolerance"""
        unique_vectors = []

        for vec in cycle_values:
            is_duplicate = False
            for existing in unique_vectors:
                if all(abs(vec[var] - existing[var]) < tolerance for var in self.variables):
                    is_duplicate = True
                    break

            if not is_duplicate:
                unique_vectors.append(vec)

        print(f"    Deduplicated: {len(cycle_values)} → {len(unique_vectors)} unique vectors")
        return unique_vectors

    def compute_mscc_convex_hull(self, mscc: Set[Any]) -> Tuple[List[Dict[str, float]], List[List[float]]]:
        """Compute convex hull of all simple cycle values in an MSCC - FIXED"""
        print(f"  Computing convex hull for MSCC with {len(mscc)} states...")

        cycles = self.find_simple_cycles_in_mscc(mscc)
        print(f"  Found {len(cycles)} simple cycles")

        if not cycles:
            return [], []

        # Compute value vectors for each cycle
        cycle_values = []
        for i, cycle in enumerate(cycles):
            values = self.compute_cycle_values(cycle)
            cycle_values.append(values)

        # Deduplicate vectors
        unique_vectors = self.deduplicate_cycle_vectors(cycle_values)

        # Convert to numerical points for convex hull computation
        variable_list = sorted(self.variables)  # Fixed order for dimensions
        points = []
        for vec in unique_vectors:
            point = [vec[var] for var in variable_list]
            points.append(point)

        print(f"    Unique cycle vectors:")
        for i, vec in enumerate(unique_vectors):
            vec_str = ", ".join(f"{var}:{vec[var]:.3f}" for var in variable_list)
            print(f"      Vector {i + 1}: {{{vec_str}}}")

        # Compute full-dimensional convex hull
        full_dim_hull = None
        if len(unique_vectors) >= len(variable_list) + 1:  # Need n+1 points for n-dim hull
            try:
                points_array = np.array(points)
                full_dim_hull = ConvexHull(points_array)

                print(f"Full-Dimensional Convex Hull Analysis:")
                print(f"    Dimension: {len(variable_list)} ({', '.join(variable_list)})")
                print(f"    Vertices: {len(full_dim_hull.vertices)}")
                print(f"    Volume: {full_dim_hull.volume:.6f}")
                print(f"    Vertex points (full dimension):")
                for vertex_idx in full_dim_hull.vertices:
                    vertex_point = points_array[vertex_idx]
                    point_str = ", ".join(f"{val:.3f}" for val in vertex_point)
                    print(f"      [{point_str}]")

            except Exception as e:
                print(f"Full-dimensional convex hull failed: {e}")
                full_dim_hull = None

        # Also compute 2D visualization if we have at least 2 variables
        if len(variable_list) >= 2:
            self._plot_2d_convex_hull(unique_vectors, variable_list[:2])

        return unique_vectors, points

    def _plot_2d_convex_hull(self, cycle_values: List[Dict[str, float]], vars_to_plot: List[str]):
        """2D visualization helper - FIXED"""
        try:
            if len(cycle_values) < 3:
                return

            points = []
            for values in cycle_values:
                point = [values.get(vars_to_plot[0], 0), values.get(vars_to_plot[1], 0)]
                points.append(point)

            points_array = np.array(points)
            hull = ConvexHull(points_array)

            print(f"2D Visualization ({vars_to_plot[0]} vs {vars_to_plot[1]}):")
            print(f"    Vertices: {len(hull.vertices)}")
            print(f"    Area: {hull.volume:.6f}")

        except Exception as e:
            print(f"2D convex hull visualization skipped: {e}")

    def analyze_mscc_value_region(self, mscc: Set[Any]) -> Dict[str, Any]:
        """Complete value region analysis for an MSCC - FIXED"""
        print(f"\nVALUE REGION ANALYSIS FOR MSCC")
        print(f"   MSCC size: {len(mscc)} states")

        # Get unique cycle vectors and convex hull
        unique_vectors, hull_points = self.compute_mscc_convex_hull(mscc)

        if not unique_vectors:
            return {
                'cycles_found': 0,
                'unique_vectors': [],
                'convex_hull_points': [],
                'variables': sorted(self.variables),
                'dimension': 0
            }

        # Compute exact value ranges
        variable_list = sorted(self.variables)
        value_ranges = {}
        for var in variable_list:
            values = [v[var] for v in unique_vectors]
            value_ranges[var] = {
                'min': min(values),
                'max': max(values),
                'avg': sum(values) / len(values)
            }

        result = {
            'cycles_found': len(unique_vectors),
            'unique_vectors': unique_vectors,
            'convex_hull_points': hull_points,
            'value_ranges': value_ranges,
            'variables': variable_list,
            'dimension': len(variable_list),
            'full_dimensional_hull': len(hull_points) >= len(variable_list) + 1
        }

        print(f"   Value ranges (full dimension):")
        for var in variable_list:
            ranges = value_ranges[var]
            print(f"     {var}: [{ranges['min']:.6f}, {ranges['max']:.6f}] (avg: {ranges['avg']:.6f})")

        print(f"   Convex hull computed in {len(variable_list)}D: [{', '.join(variable_list)}]")

        return result
class EnhancedLTLimProcessor(WSLSpotLTLimProcessor):
    """Enhanced processor with product construction - COMPLETELY FIXED"""

    def __init__(self, wsl_script_path, qks: QuantitativeKripkeStructure = None):
        super().__init__(wsl_script_path)
        self.qks = qks or self._create_example_qks()
        self.z3_solver = WSLZ3Solver(addrOfZ3Solver)  # Z3 in WSL

    def _create_example_qks(self):
        """Create an example Quantitative Kripke structure for testing"""
        states = {'s0', 's1', 's2', 's3'}
        init_state = 's0'
        edges = {
            ('s0', 's1'), ('s0', 's2'),
            ('s1', 's0'), ('s1', 's2'), ('s1', 's3'),
            ('s2', 's1'), ('s2', 's3'),
            ('s3', 's0'), ('s3', 's2')
        }
        boolean_vars = {'p', 'q', 'r'}
        logical_formulas = {
            's0': {'p'},
            's1': {'q'},
            's2': {'p', 'r'},
            's3': {'q', 'r'}
        }
        numeric_values = {
            's0': {'x': 1.0, 'y': 2.0, 'z': 0.5},
            's1': {'x': 3.0, 'y': 1.0, 'z': 1.5},
            's2': {'x': 2.0, 'y': 3.0, 'z': 0.8},
            's3': {'x': 4.0, 'y': 0.5, 'z': 2.0}
        }

        return QuantitativeKripkeStructure(
            states, init_state, edges, boolean_vars, logical_formulas, numeric_values
        )

    def build_product_for_disjunct(self, chi, xi, nbw_result):
        """Build product K × Aξ for a single disjunct.

        Raises LTLTranslationError if nbw_result reports a failed
        translation, and ProductConstructionError if building the product
        raises. It never returns None: a None product used to be recorded
        as 'no fair MSCCs', which verify_single then reported as UNSAT."""
        print(f"  DEBUG: Starting product build for ξ='{xi}'")

        if not nbw_result or not nbw_result.get('success', False):
            error = (nbw_result or {}).get('error', 'no translation result')
            print(f"- Cannot build product - NBW conversion failed for: {xi}")
            raise LTLTranslationError(f"LTL-to-NBW translation failed for disjunct xi={xi!r} "
                                      f"(chi={chi!r}): {error}")

        try:
            # Create NBW from HOA format
            hoa_string = nbw_result['hoa_format']
            print(f"  DEBUG: HOA string length: {len(hoa_string)}")

            buchi_automaton = NBW(hoa_string)
            print(f"  DEBUG: NBW created: {buchi_automaton}")

            print(f"  DEBUG: About to create ProductAutomaton...")
            print(f"  DEBUG: ProductAutomaton type: {type(ProductAutomaton)}")

            # FIX: Make sure we're calling the class constructor
            product = ProductAutomaton(
                qks=self.qks,
                buchi_automaton=buchi_automaton,
                propositions=self.qks.boolean_vars
            )

            print(f"- Product K × Aξ: {product}")
            return product

        except Exception as e:
            print(f"- Error building product: {e}")
            import traceback
            traceback.print_exc()
            raise ProductConstructionError(f"product construction failed for disjunct xi={xi!r} "
                                           f"(chi={chi!r}): {type(e).__name__}: {e}") from e

    def _check_fair_computations(self, product: ProductAutomaton, chi: str, metrics=None):
        "Check if product has fair computations using SCC analysis - PHASE 1, 2 & 3.\n\n        `metrics`, if given a dict, is updated in place with 'scc_time'\n        (MSCC-decomposition time) and, on the flow-LP fast path,\n        'lp_calls'/'flow_lp_time' -- purely additive instrumentation,\n        default None leaves behavior unchanged."

















        print(f"-Checking for fair computations satisfying: {chi}")

        # Phase 1: MSCC analysis
        t0 = time.perf_counter() if metrics is not None else None
        product.print_mscc_analysis()
        fair_msccs = product.get_reachable_fair_msccs()
        if metrics is not None:
            metrics['scc_time'] = metrics.get('scc_time', 0.0) + (time.perf_counter() - t0)

        if not fair_msccs:
            print(f"-Phase 1-2-3 Result: No fair MSCCs found")
            return {
                'fair_msccs_exist': False,
                'fair_mscc_count': 0,
                'limit_avg_satisfiable': False,
                'value_regions': [],
                'chi': chi,
                'phase3_result': 'NO_FAIR_MSCCS'
            }

        print(f"-Phase 1: Found {len(fair_msccs)} fair MSCC(s)")

        fragment_bounds = extract_supported_fragment(chi)
        if fragment_bounds is None:
                                                                     
            # legacy cycle-enumeration fallback -- raise explicitly
            # instead of silently dispatching to
            # _check_fair_computations_cycle_enum (kept in the repository
            # only as diagnostic/internal code; see its own docstring and
            # UnsupportedQuantitativeSpecificationError's).
            raise UnsupportedQuantitativeSpecificationError(
                f"quantitative specification {chi!r} is outside EVE-MP's exact supported "
                f"fragment (conjunctions of non-strict LimInfAvg(var) >= c); LimSupAvg, "
                f"strict inequalities (>, <), <=, and disjunctions are not supported."
            )

        return self._check_fair_computations_flow_lp(product, chi, fair_msccs, fragment_bounds, metrics=metrics)

    def _check_fair_computations_flow_lp(self, product: ProductAutomaton, chi: str, fair_msccs, bounds, metrics=None):
        """Fast path: ComponentCheck via the edge-flow LP (flow_lp.py),
        for chi in the LimInfAvg(var)>=c conjunction fragment only. Never
        calls find_simple_cycles_in_mscc / compute_cycle_values /
        compute_mscc_convex_hull.

        Passes `required_witness_sets=[mscc & product.accepting_states]`
        to mscc_flow_feasibility: under EVE-MP's finite-memory/ultimately-
        periodic witness semantics, GF (Buchi recurrence) -- like GR(1)'s
        guarantee recurrence, fixed earlier -- needs the SAME circulation
        that meets `bounds` to also give the accepting witness set
        positive frequency, not merely "some circulation meets `bounds`"
        checked separately from "the MSCC contains an accepting state"
        (Lemma 4.1/4.2 splicing constructs a witness visiting the
        accepting state at an ever-growing gap, which is not ultimately
        periodic/finite-memory -- see flow_lp.py's own docstring). This
        automaton is always produced via spot's `translate('Buchi',
        'SBAcc')` (core/spot_nbw.py) -- a single, non-generalized,
        state-based acceptance set -- so `product.accepting_states` is
        exactly the ONE recurrence witness set needed here; each `mscc`
        was already filtered to intersect it (ProductAutomaton.
        check_fairness / get_reachable_fair_msccs), so the passed set is
        always nonempty."""
        print(f"-χ='{chi}' is in the LimInfAvg(var)>=c fragment -- using edge-flow LP ComponentCheck")

        value_regions = []
        phase3_results = []
        limit_avg_satisfiable = False

        for i, mscc in enumerate(fair_msccs):
            t0 = time.perf_counter() if metrics is not None else None
            lp_result = mscc_flow_feasibility(
                product, mscc, bounds, required_witness_sets=[mscc & product.accepting_states],
                call_stats=(metrics.setdefault('feasibility_calls', []) if metrics is not None else None),
            )
            if metrics is not None:
                metrics['flow_lp_time'] = metrics.get('flow_lp_time', 0.0) + (time.perf_counter() - t0)
                metrics['lp_calls'] = metrics.get('lp_calls', 0) + 1
            value_regions.append({'method': 'flow_lp', 'mscc_size': len(mscc), 'bounds': bounds})

            if lp_result.get('feasible', False):
                print(f"-Flow-LP MSCC {i + 1}: feasible -- achievable point {lp_result.get('result_point', {})}")
                limit_avg_satisfiable = True
                phase3_results.append({
                    'feasible': True,
                    'result_point': lp_result.get('result_point', {}),
                    'weights': lp_result.get('weights', []),
                                                                         
                    # its lasso witness -- built once, inside
                    # mscc_flow_feasibility, directly from
                    # exact_feasibility's own result -- retained here
                    # rather than discarded, so a caller of
                    # complete_pipeline_with_product can access the
                    # certified finite-memory witness instead of only the
                    # float-narrowed result_point/weights above.
                    'exact_result': lp_result.get('exact_result'),
                    'lasso_witness': lp_result.get('lasso_witness'),
                    'lasso_validation': lp_result.get('lasso_validation'),
                })
            else:
                print(f"-Flow-LP MSCC {i + 1}: infeasible")
                phase3_results.append({'feasible': False, 'reason': 'LP infeasible'})

        if limit_avg_satisfiable:
            print(f"-FINAL RESULT: Fair computation satisfying χ EXISTS! (flow-LP fast path)")
        else:
            print(f"-FINAL RESULT: No fair computation satisfying χ found (flow-LP fast path)")

        return {
            'fair_msccs_exist': True,
            'fair_mscc_count': len(fair_msccs),
            'limit_avg_satisfiable': limit_avg_satisfiable,
            'value_regions': value_regions,
            'phase3_results': phase3_results,
            'chi': chi,
            'method': 'flow_lp',
        }

    def _check_fair_computations_cycle_enum(self, product: ProductAutomaton, chi: str, fair_msccs):
        'EVE-MP verification utilities.'

























        warnings.warn(
            "ltllim_parser._check_fair_computations_cycle_enum: chi=%r is outside the exact "
            "LimInfAvg(var)>=c conjunction fragment (see core/exact_feasibility.py); falling back "
            "to the legacy simple-cycle convex-hull check, which is NOT authoritative for EVE-MP's "
            "finite-memory (connected-support) semantics -- it can accept convex blends of "
            "disconnected cycles. Treat this result as diagnostic only." % (chi,),
            RuntimeWarning,
            stacklevel=2,
        )
        # Phase 2: Value region computation for each fair MSCC
        value_regions = []
        for i, mscc in enumerate(fair_msccs):
            print(f"\n-Phase 2: Analyzing value region for fair MSCC {i + 1}")
            value_region = product.analyze_mscc_value_region(mscc)
            value_regions.append(value_region)

        print(f"-Phase 2 Result: Value regions computed for {len(fair_msccs)} fair MSCCs")
        print(f"\n-Phase 3: Z3 LP Checking for χ='{chi}'")

        phase3_results = []
        limit_avg_satisfiable = False

        for i, value_region in enumerate(value_regions):
            if not value_region['unique_vectors']:
                print(f"-Phase 3 MSCC {i + 1}: No cycle vectors - skipping")
                phase3_results.append({'feasible': False, 'error': 'No cycle vectors'})
                continue

            print(
                f"-Phase 3 MSCC {i + 1}: Checking A(χ) ∩ conv(M) with {len(value_region['unique_vectors'])} cycle vectors")

            # Call WSL Z3 solver
            lp_result = self.z3_solver.check_feasibility(
                cycle_vectors=value_region['unique_vectors'],
                variables=value_region['variables'],
                limit_avg_formula=chi
            )

            if lp_result.get('success', False):
                if lp_result.get('feasible', False):
                    print(f"-Phase 3 MSCC {i + 1}: A(χ) ∩ conv(M) ≠ ∅ - SATISFIABLE!")
                    print(f"-Achievable point: {lp_result.get('result_point', {})}")
                    limit_avg_satisfiable = True
                    phase3_results.append({
                        'feasible': True,
                        'result_point': lp_result.get('result_point', {}),
                        'weights': lp_result.get('weights', [])
                    })
                else:
                    print(f"-Phase 3 MSCC {i + 1}: A(χ) ∩ conv(M) = ∅ - NOT SATISFIABLE")
                    phase3_results.append({'feasible': False, 'reason': 'LP infeasible'})
            else:
                print(f"-Phase 3 MSCC {i + 1}: Z3 solver error - {lp_result.get('error', 'Unknown error')}")
                phase3_results.append({'feasible': False, 'error': lp_result.get('error', 'Unknown error')})

        # Final result
        if limit_avg_satisfiable:
            print(f"-FINAL RESULT: Fair computation satisfying χ EXISTS!")
        else:
            print(f"-FINAL RESULT: No fair computation satisfying χ found")

        return {
            'fair_msccs_exist': True,
            'fair_mscc_count': len(fair_msccs),
            'limit_avg_satisfiable': limit_avg_satisfiable,
            'value_regions': value_regions,
            'phase3_results': phase3_results,
            'chi': chi
        }

    def complete_pipeline_with_product(self, formula_psi, metrics=None):
        """Complete pipeline including SCC analysis.

        `metrics`, if given a dict, is updated in place with
        'spot_translation_time'/'nbw_states'/'nbw_edges' (from
        complete_pipeline_with_nbw), 'product_time'/'product_states'/
        'product_edges' (summed over disjuncts here), and
        'scc_time'/'flow_lp_time'/'lp_calls' (from _check_fair_computations)
        -- purely additive instrumentation for benchmarking; default None
        leaves behavior identical to before this parameter existed."""
        print("COMPLETE PIPELINE WITH FORMAL PRODUCT CONSTRUCTION + SCC ANALYSIS")
        print("=" * 80)
        print(f"K = (P,V,S,sin,R,L) where:")
        print(f"  P (propositions) = {self.qks.boolean_vars}")
        print(f"  V (variables) = {self.qks.V}")
        print(f"  S (states) = {self.qks.states}")
        print(f"  sin (initial) = {self.qks.init_state}")
        print("=" * 80)

        try:
            print("DEBUG: Calling complete_pipeline_with_nbw from EnhancedLTLimProcessor...")
            nbw_results = self.complete_pipeline_with_nbw(formula_psi, metrics=metrics)

            if not nbw_results:
                print("No NBW results to process")
                raise CheckerOperationalError(f"no disjuncts/NBW results produced for formula {formula_psi!r}")

            print("\n" + "=" * 80)
            print("FORMAL PRODUCT CONSTRUCTION + SCC ANALYSIS")
            print("=" * 80)

            phase1_results = []
            for i, (chi, xi, nbw_result) in enumerate(nbw_results):
                print(f"\n--- Processing Disjunct {i + 1} ---")
                print(f"  χ (limit-average): {chi}")
                print(f"  ξ (LTL): {xi}")

                t0 = time.perf_counter() if metrics is not None else None
                product = self.build_product_for_disjunct(chi, xi, nbw_result)
                if metrics is not None:
                    metrics['product_time'] = metrics.get('product_time', 0.0) + (time.perf_counter() - t0)
                    if product:
                        metrics['product_states'] = metrics.get('product_states', 0) + len(product.states)
                        metrics['product_edges'] = metrics.get('product_edges', 0) + sum(
                            len(dsts) for dsts in product.transitions.values())
                print(f"-Formal product K × Aξ built successfully")

                # Phase 1: SCC and fairness analysis
                phase1_result = self._check_fair_computations(product, chi, metrics=metrics)
                phase1_results.append((chi, xi, product, phase1_result))

                if phase1_result['fair_msccs_exist']:
                    print(f"-Phase 1: Fair computations POSSIBLE for this disjunct!")
                else:
                    print(f"-Phase 1: No fair computations possible for this disjunct")

            return phase1_results

        except (UnsupportedQuantitativeSpecificationError, CheckerOperationalError):
                                                                       
            # NOT be folded into the generic handler below, which would
            # otherwise turn it into a bare `return None` indistinguishable
            # (to a caller checking truthiness, e.g. main.py's
            # verify_single) from an ordinary UNSAT/no-results outcome.
            raise

        except Exception as e:
            print(f"-Error in complete pipeline: {e}")
            import traceback
            traceback.print_exc()
            # Internal errors must not be turned into `None`, which callers
            # (main.py's verify_single) report as an UNSAT verdict, exit 1.
            raise

    def _find_reachable_accepting_states(self, product: ProductAutomaton):
        """Find accepting states reachable from initial states - FIXED"""
        reachable_accepting = set()
        visited = set()

        def dfs(state):
            if state in visited:
                return
            visited.add(state)

            if state in product.accepting_states:
                reachable_accepting.add(state)
            if state in product.transitions:
                for target in product.transitions[state]:
                    dfs(target)

        # Start DFS from all initial states
        for init_state in product.initial_states:
            dfs(init_state)

        return reachable_accepting
