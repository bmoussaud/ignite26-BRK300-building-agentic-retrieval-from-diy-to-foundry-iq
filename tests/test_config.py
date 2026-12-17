import unittest
from unittest.mock import patch

from app.config import Settings, is_running_in_production, load_local_environment, resolve_agent_mode


class EnvironmentLoadingTests(unittest.TestCase):
    def test_agent_mode_uses_production_default_unless_overridden(self) -> None:
        for production, mode, expected in [
            ("false", "auto", "local"),
            ("true", "auto", "foundry"),
            ("true", "local", "local"),
            ("false", "foundry", "foundry"),
        ]:
            with self.subTest(production=production, mode=mode), patch.dict(
                "os.environ", {"RUNNING_IN_PRODUCTION": production, "DIY_AGENT_MODE": mode}, clear=True
            ):
                self.assertEqual(resolve_agent_mode(), expected)

    def test_invalid_mode_and_missing_project_do_not_fall_back(self) -> None:
        with patch.dict("os.environ", {"RUNNING_IN_PRODUCTION": "true"}, clear=True):
            with self.assertRaisesRegex(ValueError, "AZURE_AI_PROJECT_ENDPOINT"):
                Settings.from_environment()
        with patch.dict("os.environ", {"DIY_AGENT_MODE": "remote"}):
            with self.assertRaisesRegex(ValueError, "DIY_AGENT_MODE"):
                resolve_agent_mode()

    @patch("app.config.load_azd_env")
    def test_loads_selected_azd_environment_locally(self, load_azd_env) -> None:
        with patch.dict("os.environ", {}, clear=True):
            load_local_environment()

        load_azd_env.assert_called_once_with(quiet=True)

    @patch("app.config.load_azd_env")
    def test_skips_azd_environment_in_production(self, load_azd_env) -> None:
        with patch.dict("os.environ", {"RUNNING_IN_PRODUCTION": "true"}, clear=True):
            self.assertTrue(is_running_in_production())
            load_local_environment()

        load_azd_env.assert_not_called()

    @patch("app.config.load_azd_env")
    def test_settings_do_not_require_search_query_key(self, load_azd_env) -> None:
        with patch.dict(
            "os.environ",
            {
                "FOUNDRY_IQ_SEARCH_ENDPOINT": "https://example.search.windows.net",
                "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com",
                "AZURE_STORAGE_ACCOUNT_NAME": "storage",
            },
            clear=True,
        ):
            settings = Settings.from_environment()

        self.assertEqual(settings.search_endpoint, "https://example.search.windows.net")
        load_azd_env.assert_called_once_with(quiet=True)

if __name__ == "__main__":
    unittest.main()