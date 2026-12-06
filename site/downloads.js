const latestRelease = 'https://api.github.com/repos/astra-xr/Omnora/releases/latest';
const repositoryPath = '/astra-xr/Omnora/releases/download/';

function windowsInstaller(release) {
  if (release?.draft !== false || release?.prerelease !== false ||
      typeof release.tag_name !== 'string' || !release.tag_name || !Array.isArray(release.assets)) {
    return null;
  }
  const candidates = release.assets.filter(asset => asset?.state === 'uploaded' && asset.size > 0 &&
    typeof asset.name === 'string' && /^omnora[_. -].*[_. -]windows[_. -]x64[_. -]full[_. -]setup\.exe$/i.test(asset.name));
  if (candidates.length !== 1 || typeof candidates[0].browser_download_url !== 'string') return null;
  const asset = candidates[0];
  const url = URL.canParse(asset.browser_download_url) ? new URL(asset.browser_download_url) : null;
  const expectedPath = repositoryPath + encodeURIComponent(release.tag_name) + '/' + encodeURIComponent(asset.name);
  return url?.origin === 'https://github.com' && url.pathname === expectedPath && !url.search && !url.hash &&
    !url.username && !url.password ? url.href : null;
}

async function resolveWindowsDownload() {
  try {
    const response = await fetch(latestRelease, {
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      signal: AbortSignal.timeout(4000)
    });
    if (!response.ok) return;
    const release = await response.json();
    const installer = windowsInstaller(release);
    if (!installer) return;
    document.querySelectorAll('[data-download]').forEach(link => { link.href = installer; });
    if (/^v?\d+\.\d+\.\d+$/.test(release.tag_name)) {
      document.querySelectorAll('[data-version]').forEach(label => {
        label.textContent = ' · ' + release.tag_name;
        label.hidden = false;
      });
    }
  } catch {
    // The links in the HTML already lead to the latest stable release.
  }
}

resolveWindowsDownload();
