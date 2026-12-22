from earnings_agent.scoring import guidance_rule


def test_comparison_with_guidance_is_not_a_cut():
    # Salesforce, December 2026: the guidance was raised; the currency sentence only compares.
    t = ("Salesforce now expects a reduced currency tailwind for the business relative to prior guidance. "
         "Raises midpoint of full year FY27 revenue guidance by $75M.")
    assert guidance_rule(t) == 1
    assert guidance_rule("Costs were lower than forecasted. We reaffirm our outlook.") == 0
    assert guidance_rule("We are lowering our full-year guidance.") == -1
