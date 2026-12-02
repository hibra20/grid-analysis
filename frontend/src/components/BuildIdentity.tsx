export default function BuildIdentity() {
  const { version, commit, release, dirty } = __BUILD_INFO__;
  const label = `GridLens ${version}${release ? '' : '-dev'} · ${commit}${dirty ? ' · lokale Änderungen' : ''}`;
  return <div className="build-identity" title={label} aria-label={label}>
    <span>v{version}{!release && <small> dev</small>}</span><code>{commit}</code>
  </div>;
}
