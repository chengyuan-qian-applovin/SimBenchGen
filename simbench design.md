# SimBench Design
## Asset Database
Each assest has: 
1. asset_id (dataset_name_num, e.g., taco_bruch_0)
1. type (e.g., brush)
1. path (path to the usd file, can a google drive link)
1. actions (list of applicable actions, e.g. [pick_o, brush_s], where _s mean subject, say that use this to brush other things, _o meams object, the thing being bushed) 
1. dataset: the orignal dataset it comes from, e.g. "TACO_Dataset_V1"
1. original: the original mesh file name

## Task dataset:
Each task has
1. task template string with {obj_1}, (and {obj_2} if two objects are involved)
1. object action pairs: (obj_1, action_1) (and (obj_2,action_2) if two objects are involved)
1. spatial arrangement: spatial arrangement / relation of objects, currently empty is 1 object involved and "right_of" if two are involved
1. dataset: the orignal dataset it comes from, e.g. "TACO_Dataset_V1"
1. original: the orignal task description, e.g. taco triplet description


## Step 0: Design the format of the DB
I prefer to use a python pickle file to store all these information. 
Currently support add, detele and search by action functions.
Write a python API to load and manage the DB


## Step 1: Populate both DBs use TACO dataset
1. TACO dataset assests and clips has been downloaded at gs://foundational-research/hoi-dataset/TACO_Dataset_Overall
1. Write a script to
    - Process the assests (object meshes) into to usda and usdc files, store them at gs://foundational-research/AssetDB/TACO_Dataset_V1
    - create a assest DB for these assest. You should use the object type to come up with actions. During this process, make the each object at least contains the actions from the taco clip that uses them.
    - process the clip names, make them tasks and put them into the task dataset. e.g., cut__knife__bowl means use knife to cut in the bowl, so the task template is "use {obj_1} to cut in the {obj_2}", and object action pairs: (obj_1, cut_s), (obj_2, place_o), because knife is the subject to cut, and in the bowl means place the knife in the bowl, so bowl is the object of the verb "place"  
    
    You should also create two things: 1. an object type => action table. use them as the help you populate the asset db, and you can adding more actions if you find a new action use the same object in a task. 2. task and action extraction skills (for python script that calls openai api), there are under specified tasks (like taco clip names), keep notes of the conventions and examples you convert them into tasks templates. In addition, tasks may not have explicit action word for some object. E.g. for "use {obj_1} to cut in the {obj_2}", by convention we use place as the action for obj_2. Also bookkeeping these conventions and examples.

## Step 2: write a script to use the DB
The entire pipeline to use the DB is:
1. select a task template
2. use template action to find all objects the fit the blanks in the template.
3. use the scene generation skill (see below) to generate scene with selected object
I have cloned a repo (~/sim_benchmark) that has Isaac sim scene generation skills. Install IsaacLab/Isaac Sim, and use the existing scene gen skills.
Since we already got the exact asset, we will skip the assect searching step. We will pick a spatial arrangement from the task (currently all "right_of")

Modify the sim_bench code for seamless intergraion


## Step 3
Docuement the code's purpose, the pipeline, usage and structure. 

## Important
Use as clean and readable code as possible.
There are many tasks, some can be done deterministcally use a python script and some need laguage model (you, claude code) to directly reason about it. Use as much python script as possible for maximal reproducibility.
There are also design of the database format, also use the cleanest way.

