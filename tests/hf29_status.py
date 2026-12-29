"""HF-29. Parse only these two invented project files. Never export a local STATUS."""

from baton.task_map import parse_status_map

ATLAS = """## Next
### Workspace (WS)
- [x] [WS-01] Align the workspace
  Check the sidebar and the conversation header together.
- [x] [WS-02] Restore keyboard focus (after: WS-01)
  Return to the conversation after closing search.
- [ ] [WS-03] Compare keyboard navigation (after: WS-02)
  Compare the tab order on desktop and mobile.
  - [x] Check the search field
  - [ ] Check the return shortcut
- [ ] [WS-04] (Owner) Review visual snapshots (after: WS-02)
  Review both themes before publishing.
### Release (RL)
- [ ] [RL-01] Prepare release notes (after: WS-03, WS-04)
  Describe the shortcuts and saved reading position.
- [ ] [RL-02] Check the coverage report (after: WS-03)
  Verify the 160 maps in the release build.
- [ ] [RL-03] Publish the field guide (after: RL-01, RL-02)
  Include the latest release notes.
"""

BEACON = """## Next
### Arrivals (AR)
- [x] [AR-01] Sort the flight board
  Sort arrivals by local time and gate.
- [ ] [AR-02] Show delayed flights (after: AR-01)
  Pair each update with the original time.
- [ ] [AR-03] (Owner) Review the arrivals board (after: AR-02)
  Check the gate numbers in the mobile layout.
### Station displays (SD)
- [ ] [SD-01] Check contrast at night (after: AR-01)
  Compare small text under both themes.
- [ ] [SD-02] Update the accessibility guide (after: SD-01, AR-03)
  Include examples for delayed flights.
"""


def project_maps():
    result = {}
    for repo, source in (("atlas", ATLAS), ("beacon", BEACON)):
        plan = parse_status_map(source, strict=True, owner_tag="Owner")
        if plan.problems or not plan.enabled or not any(task.owner for task in plan.tasks):
            raise ValueError(f"Invalid demonstration map for {repo}")
        result[repo] = {
            "groups": [group.to_dict() for group in plan.groups],
            "tasks": [{key: value for key, value in task.to_dict().items()
                       if key in {"id", "group", "title", "done", "owner", "deps", "desc", "subs"}}
                      for task in plan.tasks],
        }
    return result
