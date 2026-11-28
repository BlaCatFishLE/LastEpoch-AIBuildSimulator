"""BD editor timeline mode: frozen evaluations, dynamic states and saved summaries."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import uuid


def library(root):
    path=Path(os.environ.get('LE_SKILLTIMELINE_ROOT',root/'tools/skill_timeline')).resolve()
    if not (path/'skilltimeline/engine.py').is_file():raise ValueError('未找到 SkillTimeline，请检查 tools/skill_timeline 或 LE_SKILLTIMELINE_ROOT')
    if str(path) not in sys.path:sys.path.insert(0,str(path))
    return path


def timeline_available(workspace, plan, result):
    from timeline_registry import skill_timings

    try:
        library(workspace.root)
        from skilltimeline.le_bindings import bind_primary, supports_result
        if not supports_result(result):
            return False
        timing = skill_timings(workspace)
        if not timing:
            return False
        bind_primary(plan, result, timing)
    except (ImportError, ValueError, KeyError, OSError):
        return False
    return True


class TimelineMode:
    def __init__(self,workspace,calculations):
        self.workspace,self.calculations=workspace,calculations
        self.root=workspace.root

    def load(self,key,evaluation):
        self.workspace.get(key)
        path=self.calculations.paths(key,evaluation)
        read=lambda name:json.loads((path/name).read_text(encoding='utf-8'))
        if read('status.json')['status']!='completed':raise ValueError('请先完成当前配置的 DPS 计算')
        return path,read('calculation-plan.json'),read('result.json'),read('status.json')

    def provider(self,key,evaluation):
        library(self.root)
        from skilltimeline.le_dynamic import DynamicLE
        from timeline_registry import skill_timings
        path,plan,result,status=self.load(key,evaluation)
        from timeline_support import resolve_class_library,resolve_supports,resolve_rhythm
        spec=json.loads((path/'build-spec.json').read_text(encoding='utf-8'))
        timing=skill_timings(self.workspace)
        result,evaluate=self.state_solver(plan,result)
        secondary=self.secondary_plans(path,spec,result)
        controls={c['key']:c for c in result['report_details']['controls']}
        for _,other,_ in secondary:
            controls.update({c['key']:c for c in other['report_details']['controls'] if c['key'] not in controls})
        damage_ids={result['subject']['main_ability_id'], *(other['subject']['main_ability_id'] for _,other,_ in secondary)}
        auxiliaries=resolve_supports(self.workspace,spec,controls,timing=timing,include_unspecialized=True)
        auxiliaries=[profile for profile in auxiliaries if profile['skill_id'] not in damage_ids]
        known_ids=damage_ids|{profile['skill_id'] for profile in auxiliaries}
        library_profiles=resolve_class_library(self.workspace,spec,timing,known_ids)
        rotation=resolve_rhythm(spec) if 'consume_rhythm_of_fire' in controls else None
        provider=DynamicLE(plan,result,evaluate,auxiliaries=auxiliaries,timing=timing,secondary=secondary,
            rotation=rotation,library_profiles=library_profiles)
        return provider,status

    @staticmethod
    def state_solver(plan,result):
        from le_calc.plan_v4 import execute_plan_v4
        if result['subject']['main_ability_id']=='fr11mv' and 'hit_timing' not in result['report_details']:
            result=execute_plan_v4(plan,result['scenario'])
        def evaluate(states):
            if states==result['scenario']['states']:
                return result
            return execute_plan_v4(plan,dict(result['scenario'],states=states))
        return result,evaluate

    def secondary_plans(self,path,spec,result):
        """Use completed evaluations of the same frozen build and target."""
        from calculation import read,semantic
        sid=result['subject']['main_ability_id']
        candidates={'bh2','fr11mv'}-{sid}
        specialized={s['tree']['entity_id'].rsplit(':',1)[-1] for s in spec['specializations']}
        candidates &= specialized
        if not candidates:
            return []
        target=read(path/'config.json')['conditions']['target']
        selected=[]
        for entry in sorted(path.parent.glob('*/status.json'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
            source=read(entry)
            if source['status']!='completed' or entry.parent==path:
                continue
            frozen=read(entry.parent/'config.json')
            other_id=frozen['conditions']['main_skill']
            if other_id not in candidates or frozen['conditions']['target']!=target:
                continue
            if semantic(read(entry.parent/'build-spec.json'))!=semantic(spec):
                continue
            other_plan=read(entry.parent/'calculation-plan.json')
            other_result=read(entry.parent/'result.json')
            if not timeline_available(self.workspace, other_plan, other_result):
                continue
            other_result,evaluate=self.state_solver(other_plan,other_result)
            selected.append((other_plan,other_result,evaluate))
            candidates.remove(other_id)
            if not candidates:
                break
        return selected

    def bootstrap(self,key,evaluation):
        provider,status=self.provider(key,evaluation)
        current=self.workspace.config_path(key)/'timeline/current.json'
        saved=None
        if current.is_file():
            saved=json.loads(current.read_text(encoding='utf-8'))
        d=deepcopy(provider.base)
        windows=provider.result.get('windows') or provider.result['report_details']['loops'][0]['windows']
        horizon=windows[-1]['window_s']
        d['settings'].update(stop_cast_s=horizon,observe_until_s=horizon)
        primary=provider.result.get('subject',{}).get('main_ability_id',next(iter(d['skills'])))
        d['name']='BD 时间轴 · '+d['skills'][primary].get('name',primary)
        d['le_buff_windows']=[]
        old=saved['document'] if saved else None
        if old and old.get('le_primary_skill_id',next(iter(old['skills'])))==primary:
            for field in ('settings','tracks','output_skill_ids','le_buff_windows','le_pass_times_s'):
                if field in saved['document']:d[field]=deepcopy(saved['document'][field])
            d['tracks']=[track for track in d['tracks'] if track.get('skill_id',primary) in d['skills']]
            d['output_skill_ids']=[sid for sid in d.get('output_skill_ids',[primary]) if sid in d['skills'] and d['skills'][sid].get('le_damage_supported') is not False]
        d['le_primary_skill_id']=primary
        return d

    def simulate(self,key,evaluation,document,save=False):
        from service import atomic,now
        from calculation import document_key
        library(self.root)
        from skilltimeline import simulate
        p,status=self.provider(key,evaluation)
        prepared=p.prepare(document)
        result=simulate(prepared,provider=p)
        if prepared.get('triggered_casts'):result['le_runtime_tracks']=prepared['tracks']
        result['le_authorities']={key:'timeline' for key in p.timeline_owned}
        result['le_skill_bindings']=p.bound.metadata()
        active={c['skill_id'] for c in result['casts']}
        assumptions=sorted({a for sid,binding in p.bound.skills.items() if sid in active for a in binding.source.get('assumptions',[])})
        fr_notes=p.bound.skills['fr11mv'].source['assumptions'] if 'fr11mv' in active else []
        library_notes=[f"{p.base['skills'][sid]['name']}：{p.base['skills'][sid]['le_timing_note']}"
                       for sid in sorted(active) if p.base['skills'][sid].get('le_timing_note')]
        result['le_modeling']={'status':'assumption' if assumptions else 'source_bound','issues':assumptions,
            'player_notes':fr_notes+library_notes,
            'auxiliary_profiles':[profile for sid,profile in p.auxiliaries.items() if sid in active]}
        result['le_effects']={eid:cfg for eid,cfg in prepared['effects'].items() if cfg.get('le_control')}
        result['le_binding']={'evaluation_id':evaluation,'document_key':status['document_key'],
                              'plan_sha256':p.result['plan_sha256'],'coverage':p.result['coverage']}
        result['le_state_evaluations']=[dict(states=dict(key),result=value) for key,value in p.evaluations.items()]
        if p.secondary:
            result['le_secondary_state_evaluations']=[dict(skill_id=sid,states=dict(key),result=value)
                for (sid,key),value in p.secondary_evaluations.items()]
        if save:
            current=self.workspace.get(key)
            if document_key(current)!=status['document_key']:raise ValueError('构筑或条件已更改，请先重新计算 DPS，再保存时间轴')
            run=uuid.uuid4().hex
            path=self.workspace.config_path(key)/'timeline/runs'/run
            summary=dict(run_id=run,evaluation_id=evaluation,document_key=status['document_key'],saved_at=now(),
                plan_key=status.get('plan_key'),
                stop_cast_s=document['settings']['stop_cast_s'],observe_until_s=document['settings']['observe_until_s'],
                damage=result['summary']['observed_damage'],dps=result['summary']['observed_average_dps'],
                stop_damage=result['summary']['stop_window_damage'],stop_dps=result['summary']['stop_window_average_dps'],
                url='/timeline?id='+key+'&evaluation='+evaluation)
            atomic(path/'input.json',document);atomic(path/'result.json',result);atomic(path/'summary.json',summary)
            atomic(self.workspace.config_path(key)/'timeline/current.json',dict(document=document,document_key=status['document_key'],summary=summary))
            return summary
        return result

    def validate_document(self,key,evaluation,document):
        provider,_=self.provider(key,evaluation)
        provider.prepare(document)
        return dict(document,skills=provider.base['skills'],effects=provider.base['effects'],initial=provider.base['initial'])

    def page(self,key,evaluation,token):
        p,status=self.provider(key,evaluation)
        context=dict(id=key,evaluation=evaluation,token=token,
                     controls=[c for c in p.controls.values() if not c.get('readonly')],auxiliary_skills=list(p.auxiliaries.values()))
        path=library(self.root)/'skilltimeline/web/index.html'
        html=path.read_text(encoding='utf-8').replace('href="/style.css"','href="/timeline-assets/style.css"').replace('src="/app.js"','src="/timeline-assets/app.js"')
        html=html.replace('<script type="module"', '<script>window.LE_TIMELINE='+json.dumps(context,ensure_ascii=False).replace('<','\\u003c')+';</script><script type="module"')
        html=html.replace('SkillTimeline · 时序实验室','BD 时间轴模式').replace('COMBAT TIMELINE / 05','BUILD TIMELINE').replace('测试场景','计算配置').replace('SkillTimeline · 独立机制测试','BD 技能时间轴')
        return html.encode('utf-8')


def saved_status(workspace,key,doc_key):
    path=workspace.config_path(key)/'timeline/current.json'
    if not path.is_file():return None
    saved=json.loads(path.read_text(encoding='utf-8'))
    return dict(saved['summary'],stale=saved['document_key']!=doc_key)


def current_report_view(content, path, key, evaluation, workspace):
    """Project the current timeline capability into an immutable report."""
    import re

    html = content.decode('utf-8')
    match = re.search(r'<script[^>]*id="le-recalc-bindings"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        return content
    result = json.loads((path/'result.json').read_text(encoding='utf-8'))
    plan = json.loads((path/'calculation-plan.json').read_text(encoding='utf-8'))
    available = timeline_available(workspace, plan, result)
    if available == ('id="tab-timeline-mode"' in html):
        return content
    binding = json.loads(match[1])
    if available:
        binding['timeline_url'] = '/timeline?id=' + key + '&evaluation=' + evaluation
    else:
        binding.pop('timeline_url', None)
    from le_calc.plan_v4 import render_report_v6
    from le_calc.report_fingerprint import renderer_fingerprint
    binding['renderer_fingerprint'] = renderer_fingerprint(workspace.root)
    return render_report_v6(result, binding).encode('utf-8')
