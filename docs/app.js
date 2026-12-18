(() => {
  "use strict";

  const RELEASES_API_URL = "https://api.github.com/repos/ishalatif/CELERIS/releases";

  document.addEventListener("DOMContentLoaded", hydrateLatestRelease);

  async function hydrateLatestRelease() {
    try {
      const response = await fetch(RELEASES_API_URL, {
        headers: { Accept: "application/vnd.github+json" },
      });
      if (!response.ok) return;
      const releases = await response.json();
      if (!Array.isArray(releases) || releases.length === 0) return;

      const latest = releases.find((item) => !item.draft && !item.prerelease) || releases[0];
      const totalDownloads = countAllInstallerDownloads(releases);
      applyReleaseMetadata(latest, totalDownloads);
    } catch (_error) {
      return;
    }
  }

  function applyReleaseMetadata(release, totalDownloads) {
    const version = String(release.tag_name || "").replace(/^v/i, "");
    const installer = findWindowsInstallerAsset(release.assets || []);

    if (version) {
      setText("navVersion", `v${version}`);
      setText("metaVersion", `Versi ${version}`);
      setText("downloadLabel", `Download Celeris v${version} untuk Windows`);
    }

    if (installer && installer.browser_download_url) {
      const link = document.getElementById("downloadButton");
      if (link) {
        link.href = installer.browser_download_url;
      }
      if (installer.size) {
        setText("metaSize", `${formatSize(installer.size)} (.exe)`);
      }
    }

    if (totalDownloads > 0) {
      setText("metaDownloads", `${totalDownloads.toLocaleString("id-ID")} kali diunduh`);
    }
  }

  function findWindowsInstallerAsset(assets) {
    return (
      assets.find((asset) => String(asset.name || "").toLowerCase().endsWith(".exe")) || null
    );
  }

  function countAllInstallerDownloads(releases) {
    return releases.reduce((total, release) => {
      const assets = Array.isArray(release.assets) ? release.assets : [];
      const sum = assets
        .filter((asset) => String(asset.name || "").toLowerCase().endsWith(".exe"))
        .reduce((acc, asset) => acc + (Number(asset.download_count) || 0), 0);
      return total + sum;
    }, 0);
  }

  function formatSize(bytes) {
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function setText(id, value) {
    const element = document.getElementById(id);
    if (element) {
      element.textContent = value;
    }
  }
})();
