# B01  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B03  yes        found 1/3 at N=2 and 0/3 at N=34
# B06  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B08  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B10  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B13  yes        found 3/3 at N=1 and 2/3 at N=34
# B14  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B15  no         low severity
# B16  yes        found 3/3 at N=1 and 2/3 at N=34
# B17  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B18  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B20  no         low severity
# B21  yes        found 3/3 at N=2 and 2/3 at N=34
# B22  yes        found 2/3 at N=2 and 0/3 at N=34
# B23  yes        found 3/3 at N=1 and 0/3 at N=34
# B24  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)
# B25  yes        found 3/3 at N=2 and 1/3 at N=34
# B26  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B27  yes        found 3/3 at N=1 and 2/3 at N=34
# B28  yes        found 3/3 at N=2 and 2/3 at N=34
# B29  yes        found 3/3 at N=1 and 2/3 at N=34
# B30  yes        found 3/3 at N=1 and 2/3 at N=34
# B31  yes        found 2/3 at N=1 and 1/3 at N=34; 2 unchecked near miss(es) would not change this
# B32  no         found in every run at both ends (3/3 at N=2 and 3/3 at N=34)
# B33  no         low severity
# credited by hand: results/shehsawarali-glm-5.3-flash-fulldiff-B27-n1_34-s630/gauze_B27_N01/r1.json
# credited by hand: results/shehsawarali-glm-5.3-flash-fulldiff-B27-n1_34-s632/gauze_B27_N01/r1.json
# credited by hand: results/shehsawarali-glm-5.3-flash-fulldiff-B27-n1_34-s637/gauze_B27_N01/r1.json
# credited by hand: results/shehsawarali-glm-5.3-flash-fulldiff-B27-n1_34-s630/gauze_B27_N34/r1.json
# credited by hand: results/shehsawarali-glm-5.3-flash-fulldiff-B27-n1_34-s637/gauze_B27_N34/r1.json
# counted: 115 folders, MODEL=opencode/glm-5.3-flash, OPENCODE_VERSION=1.19.4, OPENCODE_JSON=8d74c2d085060592, REVIEW_PROMPT=ba64bd5f7c443d49
# step 2: 12 bugs x 3 seeds = 36 experiments, 108 reviews
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B03 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B13 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B16 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B21 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B22 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B23 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B25 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B27 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B28 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B29 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B30 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=630 BUG_SET=B31 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B03 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B13 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B16 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B21 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B22 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B23 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B25 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B27 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B28 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B29 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B30 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=632 BUG_SET=B31 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B03 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B13 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B16 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B21 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B22 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B23 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B25 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B27 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B28 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B29 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B30 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
(export MODEL=opencode/glm-5.3-flash MODE=fulldiff REPEATS=1 SEED=637 BUG_SET=B31 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""; ./exp.sh build && ./exp.sh run --wait)
