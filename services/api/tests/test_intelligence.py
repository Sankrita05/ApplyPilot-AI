import unittest
import tempfile
from types import SimpleNamespace

from app.intelligence import calculate_match, extract_job_requirements
from app.generation import draft_answer, make_cover_letter, tailor_text, write_latex, write_pdf
from app.job_sources import _provider_http_error, parse_greenhouse, parse_lever
from app.automation import detect_human_gate, map_candidate_fact, provider_for_url
from app.approvals import snapshot_fingerprint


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


class GenerationTests(unittest.TestCase):
    def test_tailoring_reorders_relevant_sections_without_rewriting_source_lines(self):
        source = "Candidate Name\nSkills\nPython\nProjects\nAWS and SQL project\n"
        tailored, report = tailor_text(source, {"required_skills": ["python", "sql", "aws"], "preferred_skills": []})
        self.assertEqual(report["tailored_sections"], ["preamble", "projects", "skills"])
        self.assertIn("AWS and SQL project", tailored)
        self.assertIn("Python", tailored)
        self.assertFalse(report["content_rewritten"])

    def test_latex_escapes_user_supplied_special_characters(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "resume.tex"
            write_latex(output, "R&D role", "Python_3 & SQL")
            latex = output.read_text(encoding="utf-8")
        self.assertIn(r"R\&D role", latex)
        self.assertIn(r"Python\_3 \& SQL", latex)

    def test_pdf_export_contains_resume_text(self):
        import pymupdf
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "resume.pdf"
            write_pdf(output, "Resume for AI Engineer", "Python and FastAPI experience")
            with pymupdf.open(output) as document:
                text = "\n".join(page.get_text() for page in document)
        self.assertIn("Resume for AI Engineer", text)
        self.assertIn("Python and FastAPI experience", text)

    def test_unknown_answer_is_left_for_candidate_input(self):
        job = SimpleNamespace(id="job-1", title="ML Engineer", company="Example Co")
        answer, facts, needs_input = draft_answer("Describe your leadership experience", job, {}, "Python", {})
        self.assertEqual(answer, "")
        self.assertTrue(needs_input)
        self.assertIsNone(facts["source"])

    def test_salary_answer_uses_only_candidate_preference(self):
        job = SimpleNamespace(id="job-1", title="ML Engineer", company="Example Co")
        answer, facts, needs_input = draft_answer("What is your salary expectation?", job, {}, "", {"expected_salary": "₹20 LPA"})
        self.assertEqual(answer, "₹20 LPA")
        self.assertEqual(facts["source"], "candidate preference")
        self.assertFalse(needs_input)

    def test_cover_letter_uses_resume_evidence_terms_verbatim(self):
        job = SimpleNamespace(id="job-1", title="AI Engineer", company="Example Co")
        content, provenance = make_cover_letter(job, {"required_skills": ["python", "aws"], "preferred_skills": []}, "Python development")
        self.assertIn("python", content)
        self.assertNotIn("aws", content)
        self.assertEqual(provenance["resume_evidence_terms"], ["python"])


class ProviderAdapterParsingTests(unittest.TestCase):
    def test_greenhouse_html_is_converted_to_safe_plain_text(self):
        source = SimpleNamespace(display_name="Acme")
        jobs = parse_greenhouse({"jobs": [{"id": 42, "title": "Engineer", "content":
            "&amp;lt;p&amp;gt;Python &amp;amp; SQL&amp;lt;/p&amp;gt;&amp;lt;script&amp;gt;bad()&amp;lt;/script&amp;gt;",
            "location": {"name": "Remote"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/42"}]}, source)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].external_id, "42")
        self.assertIn("Python & SQL", jobs[0].description)
        self.assertNotIn("bad()", jobs[0].description)

    def test_lever_public_posting_fields_are_normalized(self):
        source = SimpleNamespace(display_name="Acme")
        jobs = parse_lever([{"id": "abc", "text": "Data Engineer", "descriptionPlain": "Python data work",
            "applyUrl": "https://jobs.lever.co/acme/abc", "workplaceType": "remote",
            "categories": {"location": "Remote", "commitment": "Full-time"}}], source)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].workplace_type, "remote")
        self.assertEqual(jobs[0].employment_type, "Full-time")

    def test_provider_rate_limits_are_reported_as_retryable(self):
        error = _provider_http_error(SimpleNamespace(status_code=429))
        self.assertEqual(error.code, "provider_rate_limited")
        self.assertEqual(error.status_code, 429)


class AutomationSafetyTests(unittest.TestCase):
    def test_only_supported_https_ats_hosts_are_accepted(self):
        self.assertEqual(provider_for_url("https://boards.greenhouse.io/acme/jobs/1"), "greenhouse")
        self.assertEqual(provider_for_url("https://jobs.eu.lever.co/acme/123"), "lever")
        self.assertIsNone(provider_for_url("http://jobs.lever.co/acme/123"))
        self.assertIsNone(provider_for_url("https://greenhouse.io.attacker.invalid/job"))
        self.assertIsNone(provider_for_url("https://company.example/careers"))

    def test_candidate_facts_fill_only_when_verified(self):
        profile = SimpleNamespace(verified_fields={"email": True, "full_name": False},
                                  email="person@example.test", full_name="Candidate Name", phone=None, location=None)
        self.assertEqual(map_candidate_fact("Email address", "email", profile), ("email", "person@example.test"))
        self.assertEqual(map_candidate_fact("Full name", "text", profile), (None, None))

    def test_captcha_mfa_and_login_are_human_gates(self):
        self.assertEqual(detect_human_gate("Verify you are human", False, []), "verification_required")
        self.assertEqual(detect_human_gate("Enter your verification code", False, []), "mfa_required")
        self.assertEqual(detect_human_gate("Please sign in", False, []), "authentication_required")


class ApprovalFingerprintTests(unittest.TestCase):
    def test_snapshot_fingerprint_is_stable_across_key_order(self):
        self.assertEqual(snapshot_fingerprint({"a": 1, "b": {"x": 2}}),
                         snapshot_fingerprint({"b": {"x": 2}, "a": 1}))

    def test_snapshot_fingerprint_changes_when_details_change(self):
        self.assertNotEqual(snapshot_fingerprint({"answer": "first"}), snapshot_fingerprint({"answer": "edited"}))


if __name__ == "__main__":
    unittest.main()
