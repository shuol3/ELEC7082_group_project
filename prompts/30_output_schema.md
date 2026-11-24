{
  "claims": [
    {
      "text": "One atomic judgement. A single sentence, with every figure cited.",
      "type": "fact | inference",
      "evidence": ["ID"],
      "confidence": "high | medium | low"
    }
  ],
  "catalysts": [
    {
      "text": "What would move the business, grounded in a cited excerpt or figure.",
      "horizon": "0-6m | 6-18m",
      "evidence": ["ID"],
      "falsifier": "The observation that would prove this wrong."
    }
  ],
  "scenarios": {
    "bear": {"revenue_growth": -0.05, "operating_margin": 0.40, "falsifier": "..."},
    "base": {"revenue_growth": 0.10, "operating_margin": 0.45, "falsifier": "..."},
    "bull": {"revenue_growth": 0.25, "operating_margin": 0.50, "falsifier": "..."}
  },
  "missing_data": ["Sources you could not use, named plainly."]
}
