"""Reconcile wall-side strips with enclosing cabinet geometry, before FE assignment."""
def reconcile_wall_panels(units, runs, cells, ppi):
    changes = []
    for panel in units:
        if panel.get('kind') != 'PANEL' or panel['x1']-panel['x0'] > 1.6*ppi:
            continue
        pr = [r for r in runs if r['cabinet_id']==panel['cabinet_id']]
        for outer in pr:
            if outer['eval']['neighbor'] != 'WALL' or outer['eval']['expected_fe'] != 'NOT_REQUIRED':
                continue
            side = 'right' if outer['side']=='left' else 'left'
            inner = next((r for r in pr if r['side']==side),None)
            if not inner or inner['eval']['expected_fe']!='REQUIRED': continue
            x=inner['edge_x']; top=inner['y0']; bot=inner['y1']
            for c in cells.values():
                gap=c['x0']-x if side=='right' else x-c['x1']
                if c['kind'] not in ('CABINET','UNKNOWN') or not -.3*ppi<=gap<=1.25*ppi: continue
                if c['y0']>top+.5*ppi or c['y1']<bot-.5*ppi or c['x1']-c['x0']<10*ppi: continue
                if c.get('door_screen'): continue
                seeds=[s for s in cells.values() if s['kind']=='CABINET' and not s.get('door_screen') and c['x0']-.3*ppi<=s['x0'] and s['x1']<=c['x1']+.3*ppi and c['y0']-.3*ppi<=s['y0'] and s['y1']<=c['y1']+.3*ppi and min(bot,s['y1'])-max(top,s['y0'])>=3*ppi]
                if not seeds: continue
                inner['eval'].update(neighbor='CABINET',expected_fe='NOT_REQUIRED',exposure='CONCEALED',rule_ids=['FE-06'])
                inner['eval']['notes'].append('V4.17 wall-side strip borders a continuous enclosure with independent cabinet cell evidence; inner face is internal.')
                changes.append({'panel_id':panel['cabinet_id'],'side':side,'enclosure_cell':c['id'],'seed_cells':[s['id'] for s in seeds]})
                break
    return changes
