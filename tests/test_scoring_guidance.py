from earnings_agent.scoring import guidance_rule


def test_comparison_with_guidance_is_not_a_cut():
    # Salesforce, December 2026: the guidance was raised; the currency sentence only compares.
    t = ("Salesforce now expects a reduced currency tailwind for the business relative to prior guidance. "
         "Raises midpoint of full year FY27 revenue guidance by $75M.")
    assert guidance_rule(t) == 1
    assert guidance_rule("Costs were lower than forecasted. We reaffirm our outlook.") == 0
    assert guidance_rule("We are lowering our full-year guidance.") == -1


def test_cost_budgets_and_range_positions_are_not_cuts():
    assert guidance_rule("Reducing full-year capital expenditure forecast to $300 million. "
                         "These support an increased outlook for the year.") == 1
    assert guidance_rule("We are raising the lower end of our annual revenue guidance.") == 1
    assert guidance_rule("We expect to be toward the lower end of the guidance range.") == 0
    assert guidance_rule("The Company may update or withdraw its outlook at any time. "
                         "The Company is raising its full year outlook.") == 1


def test_mixed_release_follows_earnings_per_share():
    assert guidance_rule("The Company lowered its operating margin outlook. Raises 2026 EPS outlook to $15.") == 1
    assert guidance_rule("Fiscal 2027 adjusted EPS guidance range lowered to $5.05. "
                         "Raised long-term adjusted EPS growth target.") == -1
