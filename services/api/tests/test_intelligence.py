import unittest

from app.intelligence import calculate_match, extract_job_requirements


class RequirementExtractionTests(unittest.TestCase):
    def test_extracts_required_and_preferred_skills_and_experience(self):
        requirements = extract_job_requirements(
            "We need Python, FastAPI and 3+ years of experience. Preferred: Docker and AWS."
        )
        self.assertEqual(requirements["required_skills"], ["fastapi", "python"])
        self.assertEqual(requirements["preferred_skills"], ["aws", "docker"])
        self.assertEqual(requirements["minimum_years_experience"], 3)


class MatchTests(unittest.TestCase):
    def test_match_is_explainable_and_missing_required_skills_are_warned(self):
        requirements = {"required_skills": ["python", "fastapi"], "preferred_skills": ["docker"]}
        result = calculate_match(requirements, "Built Python services", ["python"])
        self.assertEqual(result["score"], 40)
        self.assertEqual(result["assessed_weight_percent"], 40)
        self.assertEqual(result["missing_required_skills"], ["fastapi"])
        self.assertEqual(result["eligibility"], "review_required")
        self.assertIsNone(result["semantic_similarity"])

    def test_no_evidence_does_not_create_a_fake_score(self):
        result = calculate_match({"required_skills": ["python"], "preferred_skills": []}, "", [])
        self.assertIsNone(result["score"])
        self.assertEqual(result["assessed_weight_percent"], 0)
        self.assertEqual(result["score_confidence"], 0)


if __name__ == "__main__":
    unittest.main()
