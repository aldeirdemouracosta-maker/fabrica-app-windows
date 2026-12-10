# Design QA — Fábrica App desktop

## Source and implementation

- Source visual truth: `app/ui/assets/reference-source.png`, provided by the user, 1280 × 720 pixels.
- Implementation: `docs/audit-desktop/01-inicio.png`, native PySide6 window, 1280 × 720 pixels.
- Full comparison evidence: `docs/audit-desktop/comparacao-final.png`, both screenshots together on a 2560 × 754 evidence board with a 34-pixel caption row.
- Viewport/density: logical Qt viewport 1280 × 720, devicePixelRatio 1. No CSS viewport exists in this native application. Images were not stretched or density-normalized.
- State: dark theme. The reference contains sample project data and example online indicators; the implementation intentionally starts with no project and an unverified provider. Populated project, saved editor, successful gates and exported ZIP are captured separately.
- Additional evidence: `08-tema-claro.png` at 1280 × 720; `09-janela-compacta.png` at 1180 × 720. Automated resize tests also cover 1600 × 920.
- Capture: Qt `QWidget.grab()` in offscreen mode, with the Windows Segoe UI font files loaded. This is an existing native application; it was not converted into a browser-only mock. DWM frame controls are outside the capture, so their native appearance is not asserted.

## Comparison history

### Initial implementation

Compared the supplied screenshot with `../fabrica-desktop-v1.png`. Actionable differences:

- [P2] Qt stock icons had a dated multicolor appearance. Replaced their shapes with the official Microsoft Fluent System Icons subset, with the license and notice included.
- [P2] The cover crop clipped the engineer's hair. The image is now aligned to its top edge while preserving aspect ratio.
- [P2] Brand assets and the assistant portrait were missing. The supplied artwork is now rendered from the original image, without fabricated vector substitutes.
- [P2] The hero/cards rhythm drifted from the source. Header height, hero stretch, card height and spacing were adjusted and recaptured.

### Functional-state comparison

Opened the project/editor/gates/export captures in the current audit run. Found and fixed:

- [P2] Long Windows paths expanded the project card and compressed sandbox/gates controls. Horizontal size policies, path elision and tooltips now keep stable widths after opening files.
- [P2] Detailed gate text clipped inside the compact card. The card now shows a concise count with full detail in the Gates tab and a tooltip; its spacing fits the actions.
- [P2] Light theme semantic text lacked adequate visible contrast. Darker status colors and a darker brand tone were added, while the hero copy stays light and the syntax editor stays dark.

Post-fix evidence: `03-projeto.png`, `04-editor-salvo.png`, `05-gates.png`, `06-exportacao.png`, `08-tema-claro.png`, and the final side-by-side comparison. All were opened and inspected. Automated layout tests confirm that opening an editor does not enlarge the requested window at 1180, 1280 or 1600 pixels wide.

## Required fidelity surfaces

| Surface | Review |
| --- | --- |
| Fonts and typography | Segoe UI is loaded and used for the native desktop UI; Consolas is used for logs/editor. The welcome hierarchy, condensed uppercase panel labels and smaller helper text follow the reference. A slight difference in title line spacing remains a minor native typography variation. |
| Spacing/layout rhythm | Same overall regions: narrow left navigation, wide central hero, four compact cards, explorer/work area, right assistant/activity, status bar. The 1280 × 720 comparison and 1180 × 720 capture have no overlapping persistent controls. Longer content is contained or scrollable. |
| Colors/tokens | Navy/black surfaces, cyan borders/icons, green actual success and amber unverified-provider text. Light theme is additionally available. The source's fabricated 84/100 and online flags are intentionally not copied as live state. |
| Image quality/assets | Generated navy/cyan robotics workshop with engineer on the right, empty dark left side for editable UI text. Aspect ratio is preserved. Original Nexus/gear/portrait artwork is displayed from the supplied source. Icons are licensed library assets; no screenshot is used as a fake interactive interface. |
| Copy/content | Portuguese labels remain close to the source. Capability corrections are intentional: Registro replaces Terminal, GPU utilization is absent because it is not measured, network isolation is not claimed, and no fake test results are displayed. |

Focused regions were inspected in the full-resolution implementation images in addition to the side-by-side board: header metrics/actions, the four cards, editor toolbar, explorer/file paths, assistant prompt and disabled DIFF buttons. Important text and controls are readable at the comparison viewport.

## Interaction/accessibility checks

Primary interactions exercised by automated Qt tests: open/import/drop project, context menu, new file/folder, keyboard save, editor search, tabs, show/hide panels, theme, saved layout, proposal/apply/reject/rollback, gates/cancel, support ZIP, recovery and model settings. AI and inference use controlled services in tests; real model output was not validated.

Controls use native focus, tooltips and accessible names. No fictitious “Acessibilidade OK” badge is displayed. Screen readers, OS text scaling, full WCAG compliance, and the visual appearance of external Explorer/DWM windows were not certified.

## Accepted differences and follow-up polish

- P3: exact glow/bloom intensity and the illustration's facial details differ from the reference; the generated art keeps its subject, composition and palette.
- P3: icon tint, border softness and Segoe text rendering vary slightly between Qt and the raster reference.
- Intentional: compact action buttons for gates and DIFF remain visible because they perform the implemented workflows.
- Intentional: real empty/offline states, honest sandbox limitations, and logged activity replace example status values from the mockup.
- Intentional: a native Windows titlebar is preserved instead of drawing nonfunctional minimize/maximize/close graphics inside the client area.

## Implementation checklist

- [x] Reference and implementation opened in one comparison input.
- [x] All actionable P0/P1/P2 visual findings above fixed and recaptured.
- [x] Fonts, spacing, colors, assets and copy reviewed explicitly.
- [x] Core interactions and alternate window sizes checked.
- [x] Remaining functional dependencies documented separately in `docs/AUDITORIA-CONTROLES.md`.

final result: passed
