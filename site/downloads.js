const latestRelease = 'https://api.github.com/repos/astra-xr/Omnora/releases/tags/v3.1.0';
const repositoryPath = '/astra-xr/Omnora/releases/download/';

function windowsInstaller(release) {
  if (release?.draft !== false || release?.prerelease !== false ||
      typeof release.tag_name !== 'string' || !release.tag_name || !Array.isArray(release.assets)) {
    return null;
  }
  const candidates = release.assets.filter(asset => asset?.state === 'uploaded' && asset.size > 0 &&
    typeof asset.name === 'string' && /^omnora[_. -].*[_. -]windows[_. -]x64[_. -]full[_. -]setup\.exe$/i.test(asset.name));
  return candidates.length === 1 ? candidates[0] : null;
}

function verifiedAssetUrl(release, asset) {
  if (typeof asset?.browser_download_url !== 'string') return null;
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
      signal: AbortSignal.timeout(10000)
    });
    if (!response.ok) return;
    const release = await response.json();
    if (release.tag_name !== 'v3.1.0') return;
    const installer = windowsInstaller(release);
    const installerUrl = verifiedAssetUrl(release, installer);
    if (!installerUrl) return;
    document.querySelectorAll('[data-download]').forEach(link => { link.href = installerUrl; });
    if (/^v?\d+\.\d+\.\d+$/.test(release.tag_name)) {
      document.querySelectorAll('[data-version]').forEach(label => {
        label.textContent = release.tag_name;
      });
    }
    const checksum = release.assets.filter(asset => asset?.name === installer.name + '.sha256' &&
      asset.state === 'uploaded' && asset.size > 0);
    const checksumUrl = checksum.length === 1 ? verifiedAssetUrl(release, checksum[0]) : null;
    if (checksumUrl) {
      document.querySelectorAll('[data-checksum]').forEach(link => {
        link.href = checksumUrl;
        link.textContent = '下载 SHA-256 校验文件 ↗';
      });
    }
    if (typeof installer.digest === 'string' && /^sha256:[0-9a-f]{64}$/i.test(installer.digest)) {
      document.querySelectorAll('[data-digest]').forEach(code => {
        code.textContent = installer.digest.slice('sha256:'.length);
        code.hidden = false;
      });
    }
  } catch {
    // The links in the HTML already lead to the verified release assets.
  }
}

resolveWindowsDownload();
