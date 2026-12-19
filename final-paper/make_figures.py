"""Render Figures 2 and 4 from the supplied report's aggregate data."""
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
  a.text(x,y,t,fontfamily="Inter",fontsize=size,va='center',ha=ha,color=color,weight='bold' if bold else 'normal')
 def box(x,y,w,h,c):a.add_patch(Rectangle((x,y),w,h,color=c,lw=0))
 return f,a,text,box
ink='#191919'; grey='#606060'; line='#79818b'
def label(x,y,s,bold=False,sz=8.1,clr=ink,ha='left'):
 t(x,y,s,sz,bold,clr,ha)
def segment(xs,ys,c=line,w=.8):
 a.plot(xs,ys,color=c,lw=w,solid_capstyle='butt')
data=json.loads((out/'plot_data.json').read_text())
f,ax=plt.subplots(1,4,figsize=(7,2.27),sharey=True,gridspec_kw={'width_ratios':[1.23,1.23,1,1]})
f.subplots_adjust(left=.09,right=.99,bottom=.22,top=.731,wspace=.17)
cols=[blue,orange];markers=['o','s']
for i,a in enumerate(ax):
 a.set_xscale('log');a.minorticks_off();a.set_ylim(0,1.06);a.set_yticks([0,.25,.5,.75,1],['0%','25%','50%','75%','100%'])
 a.set_axisbelow(True);a.grid(axis='y',color='#dae1e7',lw=.5)
 a.tick_params(length=2,pad=3,labelsize=7.1)
 a.set_title(['a   All 22 bugs','b   Selected bugs','c   Qwen','d   GLM'][i],fontsize=8.7,weight='bold',loc='left',pad=14)
 a.text(0,1.055,['Endpoint-only GEE fit','11 Qwen · 12 GLM','14 bugs per PR','14 bugs per PR'][i],transform=a.transAxes,fontsize=7.3,color='#45596b')
 if i<2:
  a.set_xlim(650,107000)
  a.set_xticks([1000,2300,10000,74000],['1k','2.3k','10k','74k'])
 else:
  a.set_xlim(34000,81000);a.set_xticks([37000,50000,74000],['37k','50k','74k'])
 a.minorticks_off()
def point(a,x,k,n,i):
 p=k/n;z=1.96;den=1+z*z/n;c=(p+z*z/(2*n))/den;h=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
 a.vlines(x,c-h,c+h,lw=.85,color=cols[i]);a.plot(x,p,markers[i],color=cols[i],ms=6 if a==ax[0] else 5,mec='white',mew=.65)
for i,col in enumerate(cols):
 a=ax[0]
 a.fill(*zip(*data['bands'][i]),color=col,alpha=.105,lw=0)
 a.plot(*zip(*data['fits'][i]),color=col,lw=.95)
 for x,k,n in [(2300,62+i,66),(74000,47,65+i)]:
  point(a,x*(.87 if i==0 else 1.13),k,n,i)
 a=ax[1];n=[33,36][i];v=data['selected'][i]
 a.plot([x for x,k in v],[k/n for x,k in v],color=col,lw=1.15)
 for x,k in v: point(a,x,k,n,i)
 a=ax[i+2]
 for j in range(2):
  v=data['paired'][2*i+j];a.plot([x for x,k in v],[k/42 for x,k in v],color=col,lw=1.25,ls='--' if j else '-',marker=markers[i],ms=4.3,mfc='white' if j else col)
legend=[Line2D([],[],color=c,marker=m,ms=5,lw=1.25,label=l,ls='--' if j==3 else '-',mfc='white' if j==3 else c) for j,(c,m,l) in enumerate([(blue,'o','Qwen3.8 Flash'),(orange,'s','GLM 5.3 Flash'),(navy,'o','Full-PR prompt'),(navy,'o','Agent')])]
f.legend(handles=legend,ncol=4,loc='upper center',frameon=False,fontsize=8,borderaxespad=.1)
ax[0].set_ylabel('Detection rate',fontsize=8,labelpad=2)
f.text(.52,.025,'Diff size in estimated code tokens (log scale)',ha='center',fontsize=8.2)
f.savefig(out/'fig_size_tokens.pdf');plt.close(f)
expect = {"Qwen3.8 Flash": {"B01": (1, 3, 1), "B22": (0, 3, 0), "B25": (3, 3, 3), "B26": (0, 3, 0), "B33": (0, 3, 0),
                            "B03": (0, 1, 0)},
          "GLM 5.3 Flash": {"B01": (0, 3, 0), "B22": (0, 2, 0), "B25": (3, 3, 3), "B26": (0, 3, 0), "B33": (0, 3, 0),
                            "B03": (0, 1, 0)}}
rows=['B01','B22','B25','B26','B33']
f,a,t,b=canvas(244,145)
colors=['#f3f6fa','#b6d5f8','#6aabf1','#1b64be']
combined=np.zeros(3,dtype=int)
for m,(name,values) in enumerate(expect.items()):
 x=24+112*m
 label(x+53,7,name,True,8.2,ink,'center')
 totals=np.sum([values[r] for r in rows],axis=0);combined+=totals
 for j,condition in enumerate(['Alone','Related','Unrelated']):
  center=x+16+35*j
  for r,bug in enumerate(rows):
   y=24+15*r;v=values[bug][j]
   if j==0 and m==0:label(19,y,bug,False,7.5,grey,'right')
   b(center-16,y-6.4,32,12.8,colors[v])
   label(center,y,str(v),False,7.6,'white' if v>=2 else ink,'center')
  label(center,100,condition,False,7.05,grey,'center')
  label(center,121,f'{totals[j]}/15',False,7.4,ink,'center')
label(19,121,'Total',False,7.45,grey,'right')
segment([0,244],[110,110],'#ccd1d6',.55)
assert list(combined)==[7,29,7]
for k in range(4):
 b(14+k*57,134,13,6,colors[k])
 label(30+k*57,137,f'{k} of 3',False,7.1)
f.savefig(out/'fig_related_file.pdf');plt.close(f)
