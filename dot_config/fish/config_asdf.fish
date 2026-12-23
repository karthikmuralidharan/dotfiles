# ASDF configuration code
if test -z $ASDF_DATA_DIR
    set _asdf_shims "$HOME/.asdf/shims"
else
    set _asdf_shims "$ASDF_DATA_DIR/shims"
end

# Do not use fish_add_path (added in Fish 3.2) because it
# potentially changes the order of items in PATH
# Move the shim ahead of any inherited version-specific Node path.
set -gx PATH $_asdf_shims (string match -v -- "$_asdf_shims" $PATH)
set --erase _asdf_shims