scripts/publish.sh patch --publish --commit "redesign frontend and fix bugs"   

gh release create v1.0.9 \
  release/gridlens-v1.0.9.zip \
  release/gridlens-v1.0.9.sha256 \
  release/gridlens-v1.0.9.manifest.json \
  release/ieee39-example.zip \
  release/ieee39-example.sha256 \
  --repo hibra20/grid-analysis \
  --title "Multi-Source Intelligence Dashboard v1.0.9" \
  --notes-file RELEASE_NOTES.md