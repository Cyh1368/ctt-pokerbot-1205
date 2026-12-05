"""Run with Python 3. Synthetic river decisions. Units are chips."""
import itertools, math, random, statistics

SIZES = [50, 51, 75, 100, 101]
GRID = list(itertools.product([0, 4, 16], [0, .1, .25], [0, 1]))
N = 160

def make_match(seed, family):
    r = random.Random(seed)
    level, slope = r.uniform(.14,.44), r.uniform(.04,.28)
    jump = r.uniform(.13,.4)
    boundary = r.choice([50,100])
    def fold(b, t):
        smooth = level + slope*(b-50)/50
        if family == 'step': return min(.95, smooth+jump*(b>boundary))
        if family == 'smooth': return smooth
        if family == 'sticky': return .09+.05*(b/100)
        if family == 'rounded': return level + slope*(round(b/25)-2)/2
        if family == 'shift': return min(.95,smooth+jump*(b>(boundary if t<N//2 else 75)))
        if family == 'curved': return min(.94,level+slope*(b/100)**2)
    rows = []
    for t in range(N):
        u = r.random()
        rows.append(([u<fold(b,t) for b in SIZES],r.random()<.5,r.random(),r.randrange(5)))
    return rows

def score(rows, config):
    counts, folds = [0]*5,[0]*5
    total = 0
    for outcomes,value,probe,pick in rows:
        if config is None:
            arm = 0 if value else -1
        else:
            k,eps,adjacent = config
            allowed = range(5) if adjacent else [0,2,3]
            best,arm = 0,-1
            for i in allowed:
                b = SIZES[i]
                p = (folds[i]+(.3+.002*(b-50))*(k+1))/(counts[i]+k+1)
                ev = b*(1-p) if value else 100*p-b*(1-p)
                if ev>best: best,arm = ev,i
            if probe<eps:
                arm = pick if adjacent else [0,2,3][min(2,int(probe/eps*3))]
        if arm>=0:
            f = outcomes[arm]
            total += (0 if f else SIZES[arm]) if value else (100 if f else -SIZES[arm])
            counts[arm]+=1
            folds[arm]+=f
    return total/N

def pool(seed, families, n):
    return [(f,make_match(seed+j*1000+i,f)) for j,f in enumerate(families) for i in range(n)]

if __name__ == '__main__':
    train = pool(12000,['step','smooth','sticky'],60)
    ranked = sorted(((statistics.mean(score(rows,c) for _,rows in train),c) for c in GRID),reverse=True)
    print('Top training scores',ranked[:4])
    chosen = ranked[0][1]
    test = pool(24000,['step','smooth','sticky','rounded','shift','curved'],120)
    for f in ['ALL','step','smooth','sticky','rounded','shift','curved']:
        group = [rows for family,rows in test if f=='ALL' or family==f]
        for name,control in [('fixed',None),('no-neighbors',(*chosen[:2],0))]:
            delta = [score(rows,chosen)-score(rows,control) for rows in group]
            print(f,name,round(statistics.mean(delta),3),'+/-',round(1.96*statistics.stdev(delta)/math.sqrt(len(delta)),3))
