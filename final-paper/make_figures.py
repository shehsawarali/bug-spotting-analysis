"""Render Figure 4 from the supplied report's aggregate data. Figure 2 comes from analysis/make_figs.py."""
from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
import numpy as np
out=Path(__file__).resolve().parent
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'pdf.fonttype':42,'text.color':'#182d42','axes.edgecolor':'#a4b0bc','axes.linewidth':.55,'axes.spines.top':False,'axes.spines.right':False})
navy='#163651'; blue='#1166b3'; orange='#c55116'; teal='#06766c'
def canvas(w,h):
 f=plt.figure(figsize=(w/72,h/72));a=f.add_axes([0,0,1,1]);a.set(xlim=(0,w),ylim=(h,0));a.axis('off')
 def text(x,y,t,size=8,bold=False,color=navy,ha='left'):
  return a.text(x,y,t,fontfamily="Inter",fontsize=size,va='center',ha=ha,color=color,weight='bold' if bold else 'normal',linespacing=1.15)
 def box(x,y,w,h,c):a.add_patch(Rectangle((x,y),w,h,color=c,lw=0))
 return f,a,text,box
ink='#191919'; grey='#606060'; line='#79818b'
def label(x,y,s,bold=False,sz=8.1,clr=ink,ha='left'):
 return t(x,y,s,sz,bold,clr,ha)
def segment(xs,ys,c=line,w=.8):
 a.plot(xs,ys,color=c,lw=w,solid_capstyle='butt')
expect = {"Qwen3.8 Flash": {"B01": (1, 3, 1), "B22": (0, 3, 0), "B25": (3, 3, 3), "B26": (0, 3, 0), "B33": (0, 3, 0),
                            "B03": (0, 1, 0)},
          "GLM 5.3 Flash": {"B01": (0, 3, 0), "B22": (0, 2, 0), "B25": (3, 3, 3), "B26": (0, 3, 0), "B33": (0, 3, 0),
                            "B03": (0, 1, 0)}}
rows=['B01','B22','B25','B26','B33']
f,a,t,b=canvas(250,152)
heads=[]
colors=['#f3f6fa','#b6d5f8','#6aabf1','#1b64be']
combined=np.zeros(3,dtype=int)
for m,(name,values) in enumerate(expect.items()):
 x=24+115*m
 label(x+52.5,7,name,True,8.2,ink,'center')
 totals=np.sum([values[r] for r in rows],axis=0);combined+=totals
 for j,condition in enumerate(['Buggy file\nonly','+ Related\nfile','+ Unrelated\nfile']):
  center=x+16+36.5*j
  for r,bug in enumerate(rows):
   y=24+15*r;v=values[bug][j]
   if j==0 and m==0:label(19,y,bug,False,7.5,grey,'right')
   b(center-16,y-6.4,32,12.8,colors[v])
   label(center,y,str(v),False,7.6,'white' if v>=2 else ink,'center')
  heads.append(label(center,103.5,condition,False,6.6,grey,'center'))
  label(center,128,f'{totals[j]}/15',False,7.4,ink,'center')
label(19,128,'Total',False,7.45,grey,'right')
segment([0,250],[117,117],'#ccd1d6',.55)
assert list(combined)==[7,29,7]
for k in range(4):
 b(14+k*57,141,13,6,colors[k])
 label(30+k*57,144,f'{k} of 3',False,7.1)
f.canvas.draw()
r=f.canvas.get_renderer()
inv=a.transData.inverted()
bb=[inv.transform(h.get_window_extent(r)) for h in heads]
for u,v in zip(bb,bb[1:]):
 assert max(u[:,0])+2.5<min(v[:,0]),'column labels closer than 2.5 pt'
for h in heads:
 e=inv.transform(h.get_window_extent(r))
 assert max(e[:,1])<117 and min(e[:,1])>90.4,'column labels run into the cells or the rule'
f.savefig(out/'fig_related_file.pdf');plt.close(f)
