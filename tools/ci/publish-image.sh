#!/usr/bin/env bash
# Run only in the publish_image job, after all required checks pass.
set -euo pipefail

if [[ ${GITHUB_REPOSITORY:-} != hadilbelhaj/study-assistant ||
      ${GITHUB_EVENT_NAME:-} != push || ${GITHUB_REF:-} != refs/heads/main ||
      ! ${GITHUB_SHA:-} =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Image publication requires a push to the project's main branch."
    exit 1
fi
: "${GH_TOKEN:?Missing GitHub Actions token}"
: "${GHCR_PACKAGE_ID:?Set the numeric ID of the verified private package}"
image="ghcr.io/$GITHUB_REPOSITORY"
tag="$image:sha-$GITHUB_SHA"

check_main() {
    local current
    current=$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)
    if [[ $current != "$GITHUB_SHA" ]]; then
        echo "::error::main has moved. Refusing to publish a superseded build."
        exit 1
    fi
}

# A missing package also denies anonymous pulls. Never create one from this
# public repository. Require positive confirmation of existing private access.
check_private() {
    local status package
    if ! package=$(gh api users/hadilbelhaj/packages/container/study-assistant \
        --jq '[.id,.visibility] | @tsv') ||
       [[ $package != "$GHCR_PACKAGE_ID"$'\t'private ]]; then
        echo "::error::A pre-existing private GHCR package with Actions access is required."
        exit 1
    fi
    status=$(curl -sS --max-time 20 --retry 2 -o /dev/null -w '%{http_code}' \
        "https://ghcr.io/token?service=ghcr.io&scope=repository:$GITHUB_REPOSITORY:pull")
    if [[ $status != 403 && $status != 401 ]]; then
        echo "::error::Expected anonymous pull denial, received HTTP $status."
        exit 1
    fi
}

remote_digest() {
    local manifest
    manifest=$(docker buildx imagetools inspect "$1") || return 1
    awk '$1 == "Digest:" {print $2; exit}' <<< "$manifest"
}

check_main
check_private
printf '%s' "$GH_TOKEN" | docker login ghcr.io --username "$GITHUB_ACTOR" --password-stdin
trap 'docker logout ghcr.io >/dev/null' EXIT

# On a retry, reuse a previously uploaded commit instead of rebuilding it.
digest=""
if [[ $GITHUB_RUN_ATTEMPT -gt 1 ]]; then
    if previous=$(remote_digest "$tag" 2>&1); then
        echo "Reusing $tag"
        digest=$previous
    elif [[ $previous != *"not found"* && $previous != *"404"* &&
            $previous != *"manifest unknown"* ]]; then
        echo "::error::Cannot determine whether this commit was already published."
        exit 1
    fi
fi

if [[ -z $digest ]]; then
    metadata="$RUNNER_TEMP/ghcr-metadata.json"
    cache=()
    if docker buildx imagetools inspect "$image:latest" >/dev/null 2>&1; then
        cache=(--cache-from "type=registry,ref=$image:latest")
    fi
    docker buildx create --driver docker-container --use
    build=(docker buildx build --platform linux/amd64 --build-arg TORCH_VARIANT=cu130
        --label "org.opencontainers.image.revision=$GITHUB_SHA"
        --label "org.opencontainers.image.version=sha-$GITHUB_SHA"
        "${cache[@]}")
    # Finish the expensive build first. Recheck the destination before exporting
    # the cached result, in case the package was removed while the build ran.
    "${build[@]}" --output type=cacheonly .
    check_main
    check_private
    "${build[@]}" --cache-to type=inline --metadata-file "$metadata" --tag "$tag" --push .
    digest=$(jq -er '."containerimage.digest"' "$metadata")
fi

if [[ ! $digest =~ ^sha256:[0-9a-f]{64}$ || $(remote_digest "$tag") != "$digest" ]]; then
    echo "::error::The commit tag does not match the image digest."
    exit 1
fi
check_private
check_main
# Promote the verified manifest without rebuilding or loading the CUDA layers.
docker buildx imagetools create --prefer-index=false --tag "$image:latest" "$image@$digest"
if [[ $(remote_digest "$image:latest") != "$digest" ]]; then
    echo "::error::The latest tag does not match the commit tag."
    exit 1
fi
check_private
echo "::notice title=Verified private CUDA image::$image@$digest"
printf '### Private CUDA image\n\n- `%s`\n- `%s:latest`\n- Pin with `%s@%s`\n' \
    "$tag" "$image" "$image" "$digest" | tee -a "$GITHUB_STEP_SUMMARY"
