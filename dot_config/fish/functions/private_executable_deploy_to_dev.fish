function deploy_to_dev --description 'DEPRECATED: force-pushing the current branch to :dev is no longer the way to deploy'
    echo "deploy_to_dev is deprecated." >&2
    echo "It used to force-push the current branch straight to :dev -- that bypasses review and CI, and isn't the current deploy path." >&2
    echo "Use shipit instead (approves/merges the Flux image-automation PR once your change is merged and a new image is built)." >&2
    return 1
end
