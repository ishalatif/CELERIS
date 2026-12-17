"""Single source of truth for Celeris application metadata and release coordinates."""

APP_NAME = "Celeris"
APP_VERSION = "2.2.0"

GITHUB_OWNER = "ishalatif"
GITHUB_REPO = "CELERIS"
GITHUB_RELEASES_API_URL = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
GITHUB_RELEASES_PAGE_URL = (
    f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
