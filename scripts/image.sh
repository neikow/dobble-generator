#!/bin/bash
# Build the production image, start it with production's restrictions and use it.
#
#   scripts/image.sh           build and test
#   scripts/image.sh --push    then publish it to ghcr.io (needs `docker login ghcr.io`)
#
# Used by CI, and by hand when CI is unavailable. Needs Docker with buildx. The server
# deploys whatever is published as :latest, so --push refuses uncommitted changes.
set -euo pipefail
cd "$(dirname "$0")/.."

image=ghcr.io/neikow/dobble-generator
commit=$(git rev-parse HEAD)
platform=linux/amd64   # the server's

if [ "${1:-}" = --push ] && [ -n "$(git status --porcelain)" ]; then
  echo "Commit your changes first: the image is tagged with the commit." >&2
  exit 1
fi

docker buildx build --platform "$platform" --load -t "$image:latest" -t "$image:sha-$commit" \
  --label "org.opencontainers.image.source=https://github.com/neikow/dobble-generator" \
  --label "org.opencontainers.image.revision=$commit" .

name=dobble-image-test-$$
jar=$(mktemp)
cleanup() {
  docker logs "$name" 2>&1 | tail -20
  docker rm -fv "$name" >/dev/null
  rm -f "$jar"
}
docker run -d --name "$name" --platform "$platform" --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true -e DOBBLE_PASSWORD=test -p 127.0.0.1::8080 "$image:latest" >/dev/null
trap cleanup EXIT

url() { echo "http://$(docker port "$name" 8080 | head -1)"; }
get() { curl -sS --fail -b "$jar" "$@"; }
wait_up() { curl -sS --retry 40 --retry-delay 1 --retry-all-errors --fail -o /dev/null "$(url)/healthz" 2>/dev/null; }
check() { echo "ok: $1"; }

wait_up && check "starts"
get -c "$jar" -o /dev/null -d password=test "$(url)/login"
get -o /dev/null -d idea=cat "$(url)/ideas/3"
[[ $(get "$(url)/") == *">cat</textarea>"* ]] && check "saves an idea"
python3 - <<'PY' | get -o /dev/null -F "image=@-;filename=dot.gif" "$(url)/images"
import base64, sys
sys.stdout.buffer.write(base64.b64decode("R0lGODlhAQABAIAAAP8AAAAAACwAAAAAAQABAAACAkQBADs="))
PY
check "accepts a photo"
[[ $(get -o /dev/null -w '%{content_type}' "$(url)/cards.pdf?diameter=8.5&tolerance=2&margin=5") == application/pdf ]] && check "exports a PDF"
[[ $(get --max-time 3 "$(url)/events" 2>/dev/null || true) == "data: "* ]] && check "announces changes"
docker restart -t 10 "$name" >/dev/null
wait_up
[[ $(get "$(url)/") == *">cat</textarea>"* ]] && check "keeps data and sessions after a restart"

if [ "${1:-}" = --push ]; then
  docker push "$image:sha-$commit"
  docker push "$image:latest"
fi
