"""Headless native imaging and optical signature export."""
from __future__ import annotations
import argparse, json, sys
from dataclasses import replace
from pathlib import Path
from .model import Project
from .native_imaging import project_imaging_defaults, reference_telescope, simulate, sweep, export_result, image_scene


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--project',type=Path)
    group.add_argument('--reference',choices=['paraboloid','cassegrain'])
    parser.add_argument('--output',type=Path,help='New/empty directory; omit to create a unique folder under outputs/')
    parser.add_argument('--wavelength',type=float,help='Single wavelength, µm')
    parser.add_argument('--field',type=float,nargs=2,metavar=('X','Y'),help='Single entrance-local field, degrees')
    parser.add_argument('--pupil-samples',type=int)
    parser.add_argument('--fft-padding',type=int)
    parser.add_argument('--pixel-pitch',type=float,help='µm')
    parser.add_argument('--prf-pixels',type=int)
    parser.add_argument('--launch-sign',type=int,choices=[-1,1])
    parser.add_argument('--entrance-diameter',type=float,help='mm; overrides launch grid diameter')
    parser.add_argument('--obscuration',type=float,help='Explicit entrance-plane central obstruction diameter, mm')
    parser.add_argument('--focus-offset',type=float,help='mm along detector local Z')
    parser.add_argument('--allow-ideal-filter',action='store_true',default=None)
    parser.add_argument('--profile',help='Named project operating profile')
    parser.add_argument('--sweep',action='store_true',help='Use optical path wavelength and field lists')
    parser.add_argument('--focus-offsets',nargs='+',type=float,help='Sweep local detector offsets, mm')
    parser.add_argument('--all-profiles',action='store_true',help='Sweep nominal and named operating profiles')
    parser.add_argument('--sweep-plan',type=Path,help='JSON generalized sweep plan')
    parser.add_argument('--response-formats',nargs='+',choices=['h5','npy','npz','csv'],help='Export separate optical response arrays for a single run')
    parser.add_argument('--plots',action='store_true',help='Export PNG plots for a single run')
    parser.add_argument('--scene',type=Path,help='Optional nonnegative detector-grid 2D NPY scene, single run')
    args=parser.parse_args(argv)
    try:
        p=Project.load(args.project) if args.project else reference_telescope(args.reference)
        if args.output is None:
            from .sweep_inputs import new_output_folder
            args.output=new_output_folder(p.name,kind='sweep' if args.sweep or args.sweep_plan else 'imaging')
            print(f'Output folder: {args.output}',flush=True)
        if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
            raise ValueError('Output must be a new or empty directory')
        base=project_imaging_defaults(p)
        overrides={'wavelength_um':args.wavelength,'field_xy_deg':tuple(args.field) if args.field else None,
                   'pupil_samples':args.pupil_samples,'fft_padding':args.fft_padding,'pixel_pitch_um':args.pixel_pitch,
                   'prf_pixels':args.prf_pixels,'launch_sign':args.launch_sign,'entrance_diameter_mm':args.entrance_diameter,
                   'entrance_obscuration_mm':args.obscuration,'focus_offset_mm':args.focus_offset,'allow_ideal_filter':args.allow_ideal_filter}
        base=replace(base,**{k:v for k,v in overrides.items() if v is not None});base.validate()
        if args.sweep_plan:
            from .sweep_studio import run_plan
            plan=json.loads(args.sweep_plan.read_text(encoding='utf-8'))
            rows=run_plan(p,plan,args.output,base,progress=lambda i,n:print(f'Processed {i}/{n}',flush=True))
            return 0 if all(r['status']=='ok' for r in rows) else 2
        if args.sweep:
            if args.scene or args.plots: raise ValueError('--scene and --plots apply to single runs only')
            if args.profile and args.all_profiles: raise ValueError('Choose --profile or --all-profiles, not both')
            profiles=[None,*p.metadata.get('operating_profiles',{})] if args.all_profiles else [args.profile]
            rows=sweep(p,base,args.output,wavelengths=[args.wavelength] if args.wavelength else None,fields=[args.field] if args.field else None,
                       focus_offsets=args.focus_offsets,profiles=profiles,progress=lambda i,n: print(f'Processed {i}/{n} cases',flush=True))
            ok=sum(r['status']=='ok' for r in rows);print(f'{ok}/{len(rows)} succeeded. See {args.output}/sweep_metrics.csv')
            return 0 if ok==len(rows) else 2
        if args.focus_offsets or args.all_profiles: raise ValueError('Sweep options require --sweep')
        if args.profile:
            from .operating_profiles import resolve_profile
            p=resolve_profile(p,args.profile)[0]
        result=simulate(p,base);path=export_result(result,args.output)
        p.save(args.output/'source_project.json')
        if args.response_formats:
            from .signature_exchange import export_responses
            export_responses(result,args.output/'responses',formats=args.response_formats)
        if args.scene:
            import numpy as np
            np.save(args.output/'simulated_scene.npy',image_scene(np.load(args.scene,allow_pickle=False),result))
        if args.plots:
            from .imaging_plots import plot_result
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            for kind in ('PSF','PSF log','PRF','Wavefront','Pupil','Spot','MTF','Encircled energy'):
                fig=plot_result(result,kind);FigureCanvasAgg(fig);fig.savefig(args.output/(kind.lower().replace(' ','_')+'.png'),dpi=140)
        print(json.dumps(result['metrics'],indent=2));print('\n'.join(result['warnings']));print(f'Exported {path}')
        return 0
    except (ValueError,TypeError,KeyError,OSError,ImportError,RuntimeError) as exc:
        print(f'Imaging failed: {exc}',file=sys.stderr);return 1

if __name__=='__main__':sys.exit(main())
