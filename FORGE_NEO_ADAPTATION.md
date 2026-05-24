# Forge Neo Adaptation

This fork adapts sd-webui-Storyboard-Assistant for sd-webui-forge-neo.

## Scope

- Removes hardcoded references to the missing `sd-webui-MultiModal` extension path.
- Resolves shared UI/media paths against installed Forge Neo extensions.

## Validation

- Static scan confirms no remaining runtime `sd-webui-MultiModal` path references outside adaptation documentation.
- Modified Python files compile under the Forge Neo Python environment.
