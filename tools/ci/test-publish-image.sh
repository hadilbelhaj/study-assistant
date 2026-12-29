#!/usr/bin/env bash
# Keep these checks offline, even on a runner with Docker and GitHub credentials.
set -u
GITHUB_REPOSITORY=hadilbelhaj/study-assistant
GITHUB_SHA=$(printf 'a%.0s' {1..40})
GITHUB_REF=refs/heads/main
GITHUB_ACTOR=test
GH_TOKEN=stub
GHCR_PACKAGE_ID=123
RUNNER_TEMP=/dev/null
GITHUB_STEP_SUMMARY=/dev/null
expected="sha256:$(printf 'b%.0s' {1..64})"

gh() {
    if [[ $* == *"/packages/container/"* ]]; then
        case $scenario in
            missing) return 1 ;;
            registry_public) echo $'123\tpublic' ;;
            replaced) echo $'456\tprivate' ;;
            removed) [[ $built == no ]] || return 1; echo $'123\tprivate' ;;
            *) echo $'123\tprivate' ;;
        esac
        return
    fi
    if [[ $scenario == stale && $built == yes ]]; then echo newer; else echo "$GITHUB_SHA"; fi
}
curl() {
    case $scenario in
        public) echo 200 ;;
        unavailable) echo 503 ;;
        *) echo 403 ;;
    esac
}
jq() { echo "$expected"; }
docker() {
    case "$*" in
        login*) cat >/dev/null ;;
        logout*|"buildx create "*) return 0 ;;
        "buildx build "*"--output type=cacheonly .")
            [[ $* == *"--build-arg TORCH_VARIANT=cu130"* ]] || return 1
            built=yes
            echo BUILT ;;
        "buildx build "*"--tag $tag --push .") echo PUSHED ;;
        "buildx imagetools inspect "*)
            if [[ $scenario == mismatch && $* == *":sha-"* ]]; then echo "Digest: wrong"
            elif [[ $scenario == denied && $* == *":sha-"* ]]; then echo "denied" >&2; return 1
            elif [[ $scenario == retry_missing && $built == no ]]; then echo "not found" >&2; return 1
            else echo "Digest: $expected"; fi ;;
        "buildx imagetools create "*)
            [[ $* == *"--tag $image:latest $image@$expected" ]] || return 1
            echo PROMOTED ;;
        *) return 1 ;;
    esac
}

for scenario in first retry retry_missing denied pr public unavailable stale mismatch \
    missing registry_public removed replaced disabled; do
    built=no
    GITHUB_EVENT_NAME=push
    GITHUB_RUN_ATTEMPT=1
    GHCR_PACKAGE_ID=123
    case $scenario in
        retry*|denied) GITHUB_RUN_ATTEMPT=2 ;;
        pr) GITHUB_EVENT_NAME=pull_request ;;
        disabled) GHCR_PACKAGE_ID= ;;
    esac
    output=$(source tools/ci/publish-image.sh 2>&1)
    status=$?
    case $scenario in
        first|retry_missing) [[ $status == 0 && $output == *BUILT*PUSHED*PROMOTED*"$expected"* ]] ;;
        retry) [[ $status == 0 && $output != *BUILT* && $output != *PUSHED* && $output == *PROMOTED*"$expected"* ]] ;;
        mismatch) [[ $status != 0 && $output == *BUILT*PUSHED* && $output != *PROMOTED* ]] ;;
        stale|removed) [[ $status != 0 && $output == *BUILT* && $output != *PUSHED* && $output != *PROMOTED* ]] ;;
        *) [[ $status != 0 && $output != *BUILT* && $output != *PUSHED* && $output != *PROMOTED* ]] ;;
    esac || { echo "Failed $scenario ($status) $output"; exit 1; }
    echo "Passed $scenario"
done
