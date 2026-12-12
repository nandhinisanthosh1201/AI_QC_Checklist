"""Bounded, opt-out native PDF cache for read-only extraction scopes."""
from collections import OrderedDict, Counter
from contextvars import ContextVar
from functools import wraps
from time import perf_counter
import os
_active=ContextVar('page_cache',default=None)

def scoped(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        if _active.get() is not None:return fn(*args,**kwargs)
        state={'pages':OrderedDict(),'stats':Counter(),'limit':max(0,int(os.getenv('QC_CACHE_PAGES','2')))}
        token=_active.set(state)
        try:
            result=fn(*args,**kwargs)
            if isinstance(result,dict):result.setdefault('performance_profiles',{})[fn.__name__]=dict(state['stats'])
            return result
        finally:_active.reset(token)
    return wrapped

def _read(page,method,args,kwargs):
    state=_active.get(); call=getattr(page,method)
    if state is None:return call(*args,**kwargs)
    stats=state['stats']; key=(page.parent,page.number,page.rotation); sub=(method,args,tuple(sorted(kwargs.items())))
    pages=state['pages']; limit=state['limit']
    if limit and key in pages and sub in pages[key]:
        pages.move_to_end(key);stats[method+'_hits']+=1;return pages[key][sub]
    t=perf_counter(); value=call(*args,**kwargs);stats[method+'_seconds']+=perf_counter()-t;stats[method+'_misses']+=1
    if limit:
        pages.setdefault(key,{})[sub]=value;pages.move_to_end(key)
        while len(pages)>limit:pages.popitem(last=False)
    return value

def text(page,*args,**kwargs):return _read(page,'get_text',args,kwargs)
def drawings(page,*args,**kwargs):return _read(page,'get_drawings',args,kwargs)

def derived(fn):
    """Cache pure read-only page-derived structures within the existing LRU."""
    @wraps(fn)
    def wrapped(page,*args,**kwargs):
        state=_active.get()
        if state is None or not state['limit'] or os.getenv('QC_DERIVED_CACHE','1')=='0':return fn(page,*args,**kwargs)
        pages=state['pages'];key=(page.parent,page.number,page.rotation);sub=(fn.__module__,fn.__name__,args,tuple(sorted(kwargs.items())))
        stats=state['stats'];name='derived_'+fn.__name__
        if key in pages and sub in pages[key]:
            pages.move_to_end(key);stats[name+'_hits']+=1;return pages[key][sub]
        t=perf_counter();value=fn(page,*args,**kwargs);stats[name+'_seconds']+=perf_counter()-t;stats[name+'_misses']+=1
        pages.setdefault(key,{})[sub]=value;pages.move_to_end(key)
        while len(pages)>state['limit']:pages.popitem(last=False)
        return value
    return wrapped

def measured(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        state=_active.get();t=perf_counter()
        try:return fn(*args,**kwargs)
        finally:
            if state is not None:
                name='function_'+fn.__module__+'.'+fn.__name__;state['stats'][name+'_seconds']+=perf_counter()-t;state['stats'][name+'_calls']+=1
    return wrapped
