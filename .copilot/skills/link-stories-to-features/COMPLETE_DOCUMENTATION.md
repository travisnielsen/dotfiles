# Link Stories to Features documentation

This skill is part of GH Project Assistant. Documentation is maintained in:

- [Skill workflow, safety, and parameters](SKILL.md)
- [Quick start](README.md)
- [Examples](EXAMPLES.md)
- [Deployment, repair, and transfer integration](INTEGRATION.md)
- [GH Project Assistant setup and maintenance](../../../docs/gh-project-assistant/README.md)

For read-only verification:

```bash
bash "$HOME/.copilot/skills/link-stories-to-features/quickstart.sh" \
  OWNER/REPO "109:232,109:233"
```

The repository and issue numbers must be selected explicitly. The quickstart does
not create or repair links. Review current/proposed parents and obtain confirmation
before using the Python tool without `--verify-only`.
