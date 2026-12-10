# Optical Satellite Studio — operating notes

## Quick start

1. Extract the complete project into a new folder. On macOS run `bash run_macos_cad.command` inside it; on Windows run `run_windows_cad.bat`. The first launch installs dependencies; later launches reuse the environment. Use the standard launcher if solid CAD is not needed. Use `--repair` with a launcher to reinstall dependencies if necessary.
2. Select **Tools → Verify CAD engine** to actually test CadQuery. The status indicator alone checks package presence.
3. Select **Templates → Native imaging reference — Cassegrain** (or paraboloid). The original Cassegrain concept and OPIR satellite are illustrative assemblies, not solved optical prescriptions.
4. Select **Imaging → Configure and run native imaging**. Retain the reference defaults, click **Check optical path**, then **Run single imaging case**. View PSF and PRF in the result dialog.
5. Select **Imaging → Sweep Studio** for repeatable studies. Start with three wavelength values and verify all results before larger runs.

These notes apply to v0.21.4; the numerical engine and sweep behavior are unchanged from v0.21.3. This is a research preview, not an instrument qualification tool.

## Assembly, positioning and measurements

The left tree selects a component; the center displays the physical assembly; the right panel edits its properties. Use **Select** for routine editing and **Move X/Y/Z** for interactive translation. For precision use the numerical Placement fields.

- All native lengths and positions use millimeters (mm); rotations use degrees. Parent-local poses are relative to the parent group, not necessarily world coordinates. Check the hierarchy before entering coordinates. A parent move carries its children.
- Use **Assembly → Add assembly group** and the Parent component selector to organize parts. Use **Assembly → Optical element separations** and **Tools → Measure center distances** for origin-based distances. These are not necessarily optical vertex separations or surface clearances.
- Use **Assembly → Placement constraints** and **Properties → Parameter dependencies** for linked geometry; avoid conflicting constraints. A constrained or linked destination may not be directly sweepable.
- Exact solid clearances and interferences require supported B-rep geometry and CadQuery. Tools offers **Measure exact CAD clearance** and **Check solid interferences**. A sampled viewport is not an exact interference test.
- Use the camera presets, free rotation, and cutaway to inspect the layout. Cutaway is a visual preview, not a B-rep section. Visibility and actual ray traversal are distinct; verify the enabled optical components and path.

## Optical prescriptions: mirrors, lenses and aspheres

A physical CAD solid and a mathematical optical surface are different representations. The native solver traces analytic Mirror, Lens, Aperture, Filter and Detector components, not tessellated CAD faces. The optical prescription defines surface sag and normals in the component's local coordinate system.

For a mirror, select **Components → Mirror**, then edit Dimensions, Optical prescription, Optical properties and Placement in the right panel. Specify diameter, any central hole, substrate thickness, signed radius of curvature R, conic constant k, higher-order even aspheric coefficients, material, coating, position and orientation. Substrate thickness is not itself a refracting optical path for the ideal reflective face.

For a lens, select **Components → Lens** and specify diameter, center thickness, front and back signed radii, front and back conic constants and separate aspheric coefficients. The two surfaces must not intersect. Choose a transparent material with supported refractive-index data over the intended wavelengths.

The rotationally symmetric sag convention is `z(r) = c*r² / (1 + sqrt(1 - (1+k)*c²*r²)) + A4*r⁴ + A6*r⁶ + A8*r⁸ + A10*r¹⁰ + A12*r¹²`, where `c = 1/R`, r and z are in mm. The local +Z axis defines positive sag. A4, A6, A8, A10 and A12 have units mm^-3, mm^-5, mm^-7, mm^-9 and mm^-11 respectively. These are surface-sag coefficients, not Zernike wavefront coefficients. Do not paste coefficients from a different unit or normalization convention unchanged.

| k | Base conic (higher-order coefficients zero) |
|---|---|
| 0 | Sphere |
| -1 < k < 0 | Prolate ellipsoid |
| -1 | Paraboloid |
| k < -1 | Hyperboloid |
| k > 0 | Oblate ellipsoid |

For an ideal positive-radius paraboloid opening toward local +Z, collimated incident light traveling toward local -Z reflects toward a focus at local Z = R/2 relative to the vertex. This is a simple reference convention, not a universal sign rule for every folded system. The bundled reference telescope gives a working example. All higher-order coefficients may be zero for a pure conic.

Specify actual prescription data; a material alone does not determine optical power. Use **Properties → Material catalog manager** or **Physics → Material physics catalog** for spectral material data. Review data provenance, valid wavelength ranges, and any placeholder records. A coating assignment is not a guarantee of modeled coating phase, polarization or absolute efficiency.

## Imported STEP and other CAD geometry

Use **Assembly → Import STEP assembly** for a hierarchical STEP/STP file with supported assembly structure. Use **Assembly → Attach geometry files** for one or more independent parts. STEP, IGES and BREP require CadQuery; STL, OBJ, PLY, GLB/GLTF and OFF use the mesh import path. Mesh scenes may be flattened into one component. Preserve GLTF resources until bundled.

Engineering solids use CAD unit handling. For meshes, enter millimeters per source unit: mm = 1, cm = 10, m = 1000, inches = 25.4. The importer preserves source coordinates and proportions; it does not automatically center or normalize parts. Check a known dimension and orientation after import.

To use an imported mirror or lens in optical imaging:

1. Import and position the mechanical part. Identify its optical vertex, axis, aperture and prescription from drawings, metrology or a trusted optical design.
2. Add a native Mirror or Lens component and enter the corresponding mathematical prescription (see Optical prescriptions topic).
3. Align the native component's local optical surface to the CAD part using numerical placement and rotation. Component origin and optical vertex need not be identical; verify the actual surface pose. The lens back surface is offset by center thickness.
4. If appropriate, place both under a shared assembly group, or parent the analytic component to the mechanical component with the verified relative transform. Moving the parent then carries the optical definition with it. Check world placement after reparenting.
5. Include the analytic optical component, not the imported CAD proxy, in the explicit optical path. Check the path and the calculated ray layout.

**Tools → Inspect and assign CAD faces** supports semantic face assignments; it does not automatically fit aspheric coefficients or attach a native optical prescription to that face. Supported mechanical meshes, baffles and supports now block rays by default; uncheck visualization-only objects in Imaging → Opaque mechanical components. Imported geometry uses approximate triangle surface crossings.

## Optical path, wavelengths and fields

Open **Properties → Optical path and wavelengths**. Check the actual optical components and move them earlier/later to describe the order light encounters them. End with one detector. Mechanical housings and imported CAD objects are not path elements. The path cannot revisit components. A lens contributes two refracting surfaces; traversal direction determines which is encountered first.

For a conventional Cassegrain the intended order is entrance aperture → primary mirror → secondary mirror → detector. This is not generally a sorted Z-coordinate list. **Restore suggested order** is only a starting point, especially for custom folded systems. It does not change curvature or solve focus.

- Wavelengths: ascending comma-separated micrometers, e.g. `0.55, 0.65, 0.85`.
- Field pairs: X,Y in degrees, separated by semicolons, e.g. `0, 0; 0.05, 0; 0, 0.05`.
- The first element defines the native launch frame and default aperture; field angles are entrance-local. Select a stop aperture if applicable; no automatic entrance-pupil solution is implied.
- Save the path in the dialog, then use **File → Save project** to persist it. “Path defined” indicates structural readiness, not optical validation.

## Native imaging settings and preflight

Open **Imaging → Configure and run native imaging**. If the path is missing, the editor opens first. Retain reference defaults for the first run.

| Setting | Interpretation |
|---|---|
| Wavelength (µm) | Single monochromatic calculation |
| Field X/Y (degrees) | Entrance-local field angle |
| Pupil sample grid | Odd side, 17–257; denser optical sampling |
| FFT padding | 2–8; refines numerical image sampling, not the wavefront |
| Pixel pitch (µm) | Detector integration pitch, independent of CAD detector diameter |
| PRF crop side | Odd side, 3–257 detector pixels |
| Incident direction | Toward entrance-local -Z or +Z |
| Entrance diameter override | 0 uses the first optical element |
| Central obscuration | Explicit entrance-plane circular mask, in mm |
| Focus offset (mm) | Detector-local +Z displacement from nominal |

Click **Check optical path** before a full calculation. A chief reference ray must reach the detector; a pass is not proof of full-pupil focus. Explicit mirror holes and apertures can clip the modeled rays. Imported mechanical obstruction is automatic for enabled CAD components unless explicitly excluded. The ideal-filter checkbox treats filters as phase-neutral apertures only; it is not a thin-film filter solver.

For a preliminary reference run try pupil samples 33 and padding 2; compare against 65/4 and finer sampling to check convergence. Review warnings, optical clipping and crop energy. Do not interpret an unconverged or failed run as a physically valid signature.

## Results, image formation and optical response files

The result selector includes PSF (linear/log), PRF, wavefront, pupil, MTF, spot diagram and encircled energy. PSF is sampled optical intensity; PRF is detector-pixel-integrated intensity. Spot diagram is geometrical ray intersection data, not a diffraction pattern. The MTF shown is optical, not detector-inclusive. Wavefront RMS removes piston only. Relative peak is relative to the phase-free gridded pupil, not a certified Strehl ratio.

**Export full HDF5** retains arrays such as `psf`, `prf`, `wavefront_waves`, `pupil_amplitude`, `mtf`, `frequency_lp_mm`, `spot_xy_mm` and optional ray paths. Use **Imaging → Open saved native result** to inspect a saved full HDF5 analysis without changing the assembly. **Open optical response array** previews standalone HDF5/HDF, NPY, NPZ and numeric CSV/TXT/DAT matrices; select the intended dataset explicitly.

**Export response arrays…** saves `signature.h5` and `signature.npz` (keys `psf`, `prf`), separate `signature_psf.npy` / `signature_prf.npy`, CSV matrices, and metadata. Choose an empty folder. These are positive, unit-sum intensity distributions, not signed or whitened computational filters. Arrays use detector-local [Y,X] order. Metadata records physical sampling, wavelength, field and crop energy; normalized intensities are not W/mm². For scientific detector-grid image simulations, use a detector-sampled response rather than treating an oversampled optical PSF as pixels. Preserve the metadata with every array.

**Simulate local scene…** supports a local incoherent, shift-invariant image approximation; use a nonnegative detector-grid NPY image or supported PNG/JPEG/TIFF decoder. **Save scene NPY…** retains the numerical result. It does not project an arbitrary 3D scene or model detector electronics.

## Sweep Studio: values, ranges and outputs

1. Start with a native reference telescope. Choose **Imaging → Sweep Studio**.
2. Select a parameter and click **Add selected axis**; a wavelength row is already provided. In Values mode type `0.55, 0.65, 0.85`. Negative numbers, scientific notation, semicolon-separated numeric values and newline-separated values (where pasted into the input) are supported by the parser. Avoid empty entries and trailing separators. Quote material/profile labels containing commas. Use exact catalog names.
3. Alternatively choose Range mode with Start, Stop and Steps (inclusive linear spacing). Integer settings must have valid integer values; pupil and PRF side lengths must be odd.
4. Choose Cartesian grid (every combination) or One at a time + baseline (nominal plus each listed single-axis value). Live counting limits plans to 1,000 cases. Validation checks plan structure, not the physical feasibility of every case.
5. Select response formats H5, NPY, NPZ or CSV as needed. Full HDF5 and metrics are always retained. Browse to change Output root or leave the default `outputs/` in the program directory.
6. Click **Run sweep**. Each run creates a new timestamped folder automatically. Use **Open latest output** to open it. Cancel stops after the current case; partial results remain. Failed cases are recorded in `sweep_metrics.csv` rather than silently substituted.

Available settings: wavelength, field X/Y, focus offset, pixel pitch, PRF side, pupil samples, FFT padding, entrance diameter and obscuration. Component axes include absolute parent-local positions (mm), rotations (degrees), existing numeric prescription/dimension properties, and materials. These are not position offsets. To sweep around a nominal Z of 100 mm, for example, enter absolute positions `99.9, 100, 100.1`. Focus offset is a separate relative setting. Not all mechanical dimensions affect the sequential optical calculation. Linked destinations and constrained poses may be rejected.

Operating-profile sweeps use named profiles (see Physics topic). Profiles are applied first, followed by explicit sweep overrides. Each case uses a copy of the project; the nominal assembly is not overwritten.

The output folder contains `source_project.json`, `sweep_plan.json`, `sweep_metrics.csv`, `signature_manifest.json`, successful `case_####.h5`, per-case JSON and project files, and optional `responses/`. Inspect metrics and failures before using arrays. The manifest identifies case provenance and relative paths. In Advanced JSON, use **Apply JSON to table** before returning to the graphical tab. Save/load plans with the available buttons.

## Physics, materials and operating profiles

Use **Properties → Material catalog manager** for optical constants and catalog records, and **Coating catalog manager** for coating data. Use **Physics → Surface physics and scattering** for the existing surface behavior assignments. Imported spectral data must follow the catalog format and wavelength ranges. A physical property may be recorded without being consumed by the native imaging solver.

Use **Physics → Operating temperatures and alignment** to define named temperature, position and rotation offsets. Select a profile in the main window or include it as a sweep axis. This models first-order isotropic CTE geometry and available temperature-dependent index, not finite-element thermal distortion, structural stress, or a calibrated STOP model. The thermo-optical and IR emission report is separate from the normalized imaging response.

## Saving projects and exchanging files

Use **File → Save project** for the native JSON assembly. It stores geometry definitions, references, materials, hierarchy and optical path. Ordinary Save does not copy referenced CAD assets.

For projects containing external geometry use **File → Save portable project bundle**: `project.json` and `assets/` are written together; move the whole folder. Mesh assets are bundled as self-contained PLY in mm. Reopen the bundle's project.json.

| File type | Supported use |
|---|---|
| STEP/STP | Import solid parts/assemblies; export STEP package |
| IGES/IGS, BREP | Import engineering geometry |
| STL, OBJ, PLY, GLB | Mesh import and flattened export |
| GLTF, OFF | Mesh import |
| JSON | Native projects, catalogs, sweep plans, exchange manifests |
| CSV | Spectral data, external ray/irradiance data, numerical responses, sweep metrics |
| HDF5/HDF, NPZ, NPY | Response preview; H5, NPZ, NPY optical export |
| TXT/DAT | Numeric response preview |
| PNG/JPEG/TIFF | Local scene input with decoder support; CLI plots are PNG |

**File → Export mechanical mesh** writes STL/OBJ/PLY in mm and GLB in meters; world transforms are applied. Native solid tessellation may require CadQuery. STEP export requires B-rep solids; mesh-only objects are not automatically converted to solids. The Zemax handoff and optical prescription JSON exports remain available; they are not guaranteed to reconstruct a solved optical design. External optical results import uses documented ray and irradiance CSV/manifest schemas. Proprietary SolidWorks, FreeCAD, Zemax ZMX/ZOS and FBX files are not directly imported.

## Headless operation, performance and troubleshooting

Run these commands from the project directory with the virtual environment activated (macOS: `source .venv/bin/activate`; Windows: `.venv\Scripts\activate.bat`):

```
python -m optical_studio.imaging_cli --help
python -m optical_studio.imaging_cli --reference paraboloid --plots
python -m optical_studio.imaging_cli --reference paraboloid --sweep-plan examples/optical_sweep_plan.json
```

Omitting `--output` creates a unique output directory. Explicit output directories must be new or empty. Check the exit status and metrics for failures. The CLI needs no Qt GUI at runtime.

- Slow startup: after installation the launcher skips unchanged dependencies; direct `.venv/bin/python -m optical_studio` bypasses pip on macOS. Use `--repair` if needed. The first CAD operation may load the geometry engine.
- Slow component selection: keep detailed imported CAD preview disabled in Tools. Selection reuses render objects in v0.21.3+. First-time tessellation and full redraw of large models remain synchronous.
- Chief ray cannot reach a surface: check actual traversal order, incident sign, signed sag, surface pose and detector location. Use the native reference template to distinguish a prescription problem from installation problems. Do not blindly flip curvature or move components to suppress errors.
- Invalid sweep: check list separators, range step counts, units, linked parameters and the case limit. If calculations fail, inspect `sweep_metrics.csv` and per-case diagnostics.
- Missing output: check Output root and directory permissions; use Open latest output. Do not overwrite a previous run.
- CAD unavailable: Tools → Verify CAD engine; use the CAD launcher or repair its environment. Verify source files and units before importing.

The optical engine is sequential, rotationally symmetric analytic geometry with scalar near-focus Fourier diffraction. It does not yet provide general non-sequential ray branching, automatic CAD occlusion, full Huygens/vector diffraction, calibrated radiometry, polarization, stray light, freeforms, automatic optimization or broadband integration. Validate against analytical references and independent measurements or solvers. Neither a successful render nor a passed chief-ray check establishes optical accuracy.

For additional implementation details see README.md, NATIVE_IMAGING_GUIDE.md, IMAGING_INTERCHANGE_GUIDE.md, GUIDED_IMAGING_GUIDE.md, PATH_DIAGNOSTICS_GUIDE.md and PERFORMANCE_SWEEP_GUIDE.md in the project folder. Where older guides conflict on output folder creation or GUI behavior, the current operating notes take precedence.

## Template qualification and viewport zoom (v0.22.2)

Use Zoom in, Zoom out, or Fit assembly. Mouse wheel and native trackpad pinch zoom are disabled in the assembly viewport. Camera presets and selection do not reset zoom. The three formerly mechanical-only coaxial templates now have explicit paths and ideal on-axis prescriptions. Reload them from Templates; existing saved projects are not migrated. The startup Cassegrain with mechanics uses the analytic reference optical prescription; its mechanical parts are not traced. The folded three-mirror reference uses two near-plane folds and a paraboloid, not three powered mirrors. The off-axis TMA concept is an unsolved layout with placeholder prescriptions, not an imaging-qualified anastigmat. See TEMPLATE_NAVIGATION_GUIDE.md and examples/template_audit.json for the audit.
# v0.22.3 — Field batches and opaque mechanical volumes

## Quick test
1. Load Native imaging reference — paraboloid. Run nominal native imaging first.
2. Imaging → Field and wavelength batch. Enter `0,0; 0.01,0; 0,0.01` and `0.55, 0.65`. Six independent cases are planned. Run batch and view rays. The combined plot shows at most 20 successful cases and 12 rays per case. Individual results are retained in `outputs/fields_*`.
3. Imaging → Detector configuration: set columns 512, rows 256, pitch x 5 µm, pitch y 10 µm. Save. Reopen Field and wavelength batch and check Export equal-weight rectangular sensor preview. Run. The NPY array has shape (256,512); JSON records the layout and per-case fraction. This is a sum of unit-normalized successful local PSFs, not calibrated flux, spectral integration, or an image of a 3D scene. The preview clips to the rectangle, not the circular detector diameter. Local PRF export still uses the existing square-pixel settings. Maximum preview size 4,194,304 pixels.
4. To test blocking, load the native paraboloid, add a housing with local position (0,0,250) mm, outer diameter 60 mm, inner diameter 40 mm, length 5 mm. Run with pupil samples 33 before enabling it. Imaging → Opaque mechanical components: select only the test housing, save, repeat the same imaging case. Compare `detector_rays` and the surface trace `mechanical_blocked` and `mechanical_by_component` counts. Uncheck it to restore the baseline. The reference launch plane is just ahead of the entrance; only segments between launch and detector are tested.
5. Sweep Studio remains available for other parameter variations. Existing output formats and button-only assembly zoom are unchanged.

## Limitations
In v0.22.4 opaque mechanical volumes are automatic and use analytic annular cylinders, rectangular bench boxes, approximate spider hub/arm volumes and vane slabs. Imported STEP and mesh geometry uses tessellated triangle crossings. No scattering, reflection from chassis, or non-sequential ray tracing. Chief-ray preflight ignores mechanical blockers, as it ignores aperture clipping. Loss counts are assigned in component iteration order if volumes overlap, not physical first-hit order. Fully blocked cases fail. Diffraction from sampled surviving pupils is approximate; verify convergence and do not treat it as a validated stray-light or obstruction diffraction solver. Existing projects now default to opaque mechanical components; legacy opt-in selections do not restrict the new default. The field batch uses project imaging defaults, not unsaved settings from another dialog. Sensor preview sums independent cases with equal weights and ignores throughput; it is not a physical broadband exposure. The batch runs in a worker, with cancellation between cases. GUI behavior has not been tested on macOS or Windows.

## Automatic obstructions and native imaging lists (v0.22.4)

Supported enabled mechanical objects and imported CAD block rays by default. Use Imaging → Opaque mechanical components to uncheck visualization-only parts, especially imported optical geometry duplicated by an analytical mirror or lens. CAD uses triangle crossings (0.1 mm requested tessellation tolerance for solids), not exact B-rep intersections; large meshes can be slow. A ray starting inside a mesh is not explicitly classified. No scattering or mechanical reflection. Chief preflight remains a mathematical reference, not a pupil survival test.

Configure and run native imaging accepts comma-separated values directly for wavelength, field X and Y, pupil samples, FFT padding, pixel pitch, PRF size, entrance diameter, obscuration and focus. Run single/check uses the first value of each axis; Run and export sweep uses the Cartesian product (up to 1000) and saves to outputs. Use saved wavelength / field axis values expands the saved paired fields to a Cartesian grid; for exact paired fields use Field and wavelength batch.

The result viewer includes a low-order Zernike fit on the normalized exit grid; this is a masked unit-disk least-squares fit, not an annular orthogonal decomposition. Response export includes an additional prf_rectangular_pixels array when a detector layout is saved; the original square-pitch prf remains unchanged. The combined sensor preview remains equal-weight, not calibrated broadband radiometry.

The bundled detailed Cassegrain spider is now at local Z=268 mm instead of 260 mm to avoid overlapping the secondary reflecting face. Reload the template to obtain the change; existing project geometry is never moved automatically.

## Ray diagnostics (v0.22.5)

See RAY_DIAGNOSTICS_GUIDE.md for equal-scale case plots, blocked paths, coefficient tables and automatic export directories.

## Advanced wavefront and detector MTF

In the native or saved result viewer select Advanced wavefront to fit disk or annular modes through radial order 10. Choose the actual exit pupil radius and obscuration, check residual and coverage, and export CSV/JSON. Select Detector MTF for optical and ideal pixel-aperture presampled curves. See ADVANCED_ANALYSIS_GUIDE.md for conventions, benchmark comparison commands and limitations.

## Materials and coating studies

Physics → Materials & Coating Studio imports source-specific tabulated YAML or CSV, evaluates planar film stacks for s/p polarization and exports wavelength/angle/thickness studies. Assignments are stored but not applied to native imaging. See MATERIALS_COATING_GUIDE.md for conventions, tests and limitations.
