"""Offline R13 admission/metadata audit, one row per *runtime* registry entry.

These probes exercise the actual read-only implementation. Neither a validated common
boundary nor a static route proves a rich document/codec/UI integration for that tool.
"""
import argparse
from collections import Counter
import inspect
import json
from pathlib import Path
import tempfile
from formabox.core import TOOLS, register_tools
from formabox.independent_batch import INDEPENDENT_TOOLS
from formabox.input_contract import contracts
from formabox.preflight_media import IMAGE_INPUTS, PDF_INPUTS, Rejected
from formabox.preflight_numeric import BOUNDS
from formabox.tool_preflight import inspect_request, parameters


def audit(folder):
    register_tools()
    rows=[]
    for tid, (spec, handler) in sorted(TOOLS.items()):
        fields=spec['params']
        # Real calls to the shared admission point: no file content is fabricated.
        req=dict(inputs=[],steps=[dict(tool=tid,params={'unknown_r13':1})],output=str(folder/'no-output'))
        unknown=inspect_request(req)
        req['steps'][0]['params']={}
        minimum=inspect_request(req)
        try:
            parameters(spec,{})
        except Rejected as exc:
            # Some tools deliberately require parameters absent in their defaults (e.g. a password).
            default_error=exc.field
        else: default_error=''
        names=[f['key'] for f in fields]
        bad_choices=[]; bad_numbers=[]; bad_toggles=[]; ignored=[]; masked=[]
        for f in fields:
            kind,key=f['kind'],f['key']
            if kind not in ('choice','number','bool'): continue
            try: parameters(spec,{key:'__R13_not_valid__'})
            except Rejected as exc:
                if exc.field==key:
                    {'choice':bad_choices,'number':bad_numbers,'bool':bad_toggles}[kind].append(key)
                else:
                    masked.append({'candidate':key,'firstBlocker':exc.field})
            else: ignored.append(key)
        contract=contracts().get(tid)
        rows.append(dict(tool=tid,label=spec['label'],category=spec['category'],
            implementation=Path(inspect.getfile(handler)).name,entry=handler.__name__,
            limits=dict(minimum=spec['minimum'],maximum=spec['maximum'] or None),
            parameters=names, numeric_bounds=sorted(BOUNDS.get(tid,{})), required_engines=spec['engines'],
            registered_path_contract=contract or None,
            strict_suffix=bool(contract and contract.get('strict') and contract.get('suffixes')),
            detailed_header='pdf' if tid in PDF_INPUTS else 'image' if tid in IMAGE_INPUTS else
                'media' if tid in ('audio.trim','audio.timeline','audio.transcribe','subtitle.extract','video.trim','video.gif','video.snapshot') else None,
            independent_files=tid in INDEPENDENT_TOOLS,unknown_parameter_blocked=unknown.get('field')=='params',
            empty_input_result=('rejected:'+minimum['field'] if 'error' in minimum else 'passed'),
            default_parameter_issue=default_error or None,invalid_choices_blocked=bad_choices,
            invalid_numbers_blocked=bad_numbers,invalid_booleans_blocked=bad_toggles,inactive_or_unchecked=ignored,other_field_blocked_first=masked))
    assert not (folder/'no-output').exists(), 'Read-only checks unexpectedly wrote a directory'
    return {'schema':1,'source':'live registry and actual admission calls; not 184 GUI scenarios',
            'totals':{'tools':len(rows),'unknown_parameter_blocked':sum(r['unknown_parameter_blocked'] for r in rows),
                      'tools_with_explicit_numeric_bounds':sum(bool(r['numeric_bounds']) for r in rows),
                      'explicit_numeric_bounds':sum(len(r['numeric_bounds']) for r in rows),
                      'choices_rejected_at_own_field':sum(len(r['invalid_choices_blocked']) for r in rows),
                      'booleans_rejected_at_own_field':sum(len(r['invalid_booleans_blocked']) for r in rows),
                      'numbers_rejected_at_own_field':sum(len(r['invalid_numbers_blocked']) for r in rows),
                      'inactive_or_unchecked':sum(len(r['inactive_or_unchecked']) for r in rows),
                      'other_blocker_first':sum(len(r['other_field_blocked_first']) for r in rows),
                      'registered_path_contracts':sum(r['registered_path_contract'] is not None for r in rows),
                      'strict_suffix_filters':sum(r['strict_suffix'] for r in rows),
                      'content_probes':dict(Counter(r['detailed_header'] or 'deferred' for r in rows)),
                      'independent':sum(r['independent_files'] for r in rows)},'tools':rows}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as folder: info=audit(Path(folder))
    if args.report: args.report.write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(info['totals'],ensure_ascii=False))
    if info['totals']['unknown_parameter_blocked']!=info['totals']['tools']: raise SystemExit(1)
