import re

LINE_SPLIT_RE = re.compile(r'[\r\n]+')
SPACE_SPLIT_RE = re.compile(r'\s+')


class BvhNode:

    def __init__(self, value=[], parent=None):
        self.value = value
        self.children = []
        self.parent = parent
        if self.parent:
            self.parent.add_child(self)

    def add_child(self, item):
        item.parent = self
        self.children.append(item)

    def filter(self, key):
        for child in self.children:
            if child.value[0] == key:
                yield child

    def __iter__(self):
        for child in self.children:
            yield child

    def __getitem__(self, key):
        for child in self.children:
            for index, item in enumerate(child.value):
                if item == key:
                    if index + 1 >= len(child.value):
                        return None
                    else:
                        return child.value[index + 1:]
        raise IndexError('key {} not found'.format(key))

    def __repr__(self):
        return str(' '.join(self.value))

    @property
    def name(self):
        return self.value[1]


class Bvh:

    def __init__(self, data):
        self.data = data
        self.root = BvhNode()
        self.frames = []
        self._joints_cache = None
        self._joint_lookup_cache = None
        self._joint_channel_start_cache = None
        self._joint_channel_index_cache = None
        self._joint_channels_cache = None
        self.tokenize()

    def tokenize(self):
        node_stack = [self.root]
        frame_time_found = False
        node = None
        for line in LINE_SPLIT_RE.split(self.data):
            stripped_line = line.strip()
            if not stripped_line:
                continue
            item = SPACE_SPLIT_RE.split(stripped_line)
            if frame_time_found:
                self.frames.append([float(value) for value in item])
                continue
            key = item[0]
            if key == '{':
                node_stack.append(node)
            elif key == '}':
                node_stack.pop()
            else:
                node = BvhNode(item)
                node_stack[-1].add_child(node)
            if key == 'Frame' and len(item) > 1 and item[1] == 'Time:':
                frame_time_found = True

    def _ensure_joint_cache(self):
        if self._joints_cache is not None:
            return

        joints = []
        joint_lookup = {}
        joint_channel_start = {}
        joint_channel_index = {}
        joint_channels = {}
        channel_start = [0]

        root_joint = next(self.root.filter('ROOT'), None)
        if root_joint:
            def iterate_joints(joint):
                joints.append(joint)
                joint_name = joint.value[1]
                joint_lookup[joint_name] = joint

                channels_data = joint['CHANNELS']
                if channels_data:
                    channels = channels_data[1:]
                    for index, channel in enumerate(channels):
                        joint_channel_index[(joint_name, channel)] = index
                    joint_channels[joint_name] = channels
                    joint_channel_start[joint_name] = channel_start[0]
                    channel_start[0] += int(channels_data[0])
                else:
                    joint_channels[joint_name] = []
                    joint_channel_start[joint_name] = channel_start[0]

                for child in joint.filter('JOINT'):
                    iterate_joints(child)

            iterate_joints(root_joint)

        self._joints_cache = joints
        self._joint_lookup_cache = joint_lookup
        self._joint_channel_start_cache = joint_channel_start
        self._joint_channel_index_cache = joint_channel_index
        self._joint_channels_cache = joint_channels

    def search(self, *items):
        found_nodes = []

        def check_children(node):
            if len(node.value) >= len(items):
                failed = False
                for index, item in enumerate(items):
                    if node.value[index] != item:
                        failed = True
                        break
                if not failed:
                    found_nodes.append(node)
            for child in node:
                check_children(child)
        check_children(self.root)
        return found_nodes

    def get_joints(self):
        self._ensure_joint_cache()
        return list(self._joints_cache)

    def get_joints_names(self):
        self._ensure_joint_cache()
        return [joint.value[1] for joint in self._joints_cache]

    def joint_direct_children(self, name):
        joint = self.get_joint(name)
        return [child for child in joint.filter('JOINT')]

    def get_joint_index(self, name):
        return self.get_joints().index(self.get_joint(name))

    def get_joint(self, name):
        self._ensure_joint_cache()
        joint = self._joint_lookup_cache.get(name)
        if joint:
            return joint
        raise LookupError('joint not found')

    def joint_offset(self, name):
        joint = self.get_joint(name)
        offset = joint['OFFSET']
        return (float(offset[0]), float(offset[1]), float(offset[2]))

    def joint_channels(self, name):
        self._ensure_joint_cache()
        channels = self._joint_channels_cache.get(name)
        if channels is not None:
            return list(channels)
        raise LookupError('joint not found')

    def get_joint_channels_index(self, joint_name):
        self._ensure_joint_cache()
        index = self._joint_channel_start_cache.get(joint_name)
        if index is not None:
            return index
        raise LookupError('joint not found')

    def get_joint_channel_index(self, joint, channel):
        self._ensure_joint_cache()
        return self._joint_channel_index_cache.get((joint, channel), -1)
        
    def frame_joint_channel(self, frame_index, joint, channel, value=None):
        joint_index = self.get_joint_channels_index(joint)
        channel_index = self.get_joint_channel_index(joint, channel)
        if channel_index == -1 and value is not None:
            return value
        return self.frames[frame_index][joint_index + channel_index]

    def frame_joint_channels(self, frame_index, joint, channels, value=None):
        values = []
        joint_index = self.get_joint_channels_index(joint)
        for channel in channels:
            channel_index = self.get_joint_channel_index(joint, channel)
            if channel_index == -1 and value is not None:
                values.append(value)
            else:
                values.append(self.frames[frame_index][joint_index + channel_index])
        return values

    def frames_joint_channels(self, joint, channels, value=None):
        all_frames = []
        joint_index = self.get_joint_channels_index(joint)
        for frame in self.frames:
            values = []
            for channel in channels:
                channel_index = self.get_joint_channel_index(joint, channel)
                if channel_index == -1 and value is not None:
                    values.append(value)
                else:
                    values.append(frame[joint_index + channel_index])
            all_frames.append(values)
        return all_frames

    def joint_parent(self, name):
        joint = self.get_joint(name)
        if joint.parent == self.root:
            return None
        return joint.parent

    def joint_parent_index(self, name):
        joint = self.get_joint(name)
        if joint.parent == self.root:
            return -1
        return self.get_joints().index(joint.parent)

    @property
    def nframes(self):
        try:
            return int(next(self.root.filter('Frames:')).value[1])
        except StopIteration:
            raise LookupError('number of frames not found')

    @property
    def frame_time(self):
        try:
            return float(next(self.root.filter('Frame')).value[2])
        except StopIteration:
            raise LookupError('frame time not found')
